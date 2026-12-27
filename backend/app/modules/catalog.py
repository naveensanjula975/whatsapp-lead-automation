"""Products, carts and orders.

All money is an integer number of hundredths. Orders are always priced from stored products,
never from client or AI input.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field, HttpUrl

from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.util import Clock, new_id, search_term, search_tokens
from app.modules.analytics import AnalyticsService
from app.modules.audit import AuditLog
from app.modules.businesses.service import BusinessService
from app.modules.crm.models import LeadStatus
from app.modules.crm.service import CrmService
from app.modules.identity.models import TenantContext
from app.platform.queue import DomainEvent, EventPublisher, Trigger
from app.platform.repository import ListPage, TenantEntity, TenantRepository, plain
from app.platform.store import DocumentStore, Filter, Transaction, doc_path


class Variant(BaseModel):
    id: str = Field(default_factory=new_id)
    size: str | None = Field(None, max_length=40)
    colour: str | None = Field(None, max_length=40)
    sku: str | None = Field(None, max_length=80)
    price_minor: int | None = Field(None, ge=0, description="Overrides the product price")
    stock: int = Field(0, ge=0)

    @property
    def label(self) -> str:
        return " / ".join(v for v in (self.size, self.colour) if v)


class ProductInput(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str = Field("", max_length=3000)
    category: str = Field("", max_length=80)
    price_minor: int = Field(ge=0)
    discount_percent: int = Field(0, ge=0, le=100)
    image_urls: list[HttpUrl] = Field(default_factory=list, max_length=10)
    variants: list[Variant] = Field(min_length=1, max_length=100)
    active: bool = True


class Product(TenantEntity):
    name: str
    description: str = ""
    category: str = ""
    currency: str
    price_minor: int
    discount_percent: int = 0
    image_urls: list[str] = Field(default_factory=list)
    variants: list[Variant]
    active: bool = True
    search_tokens: list[str] = Field(default_factory=list)

    def variant(self, variant_id: str) -> Variant:
        found = next((v for v in self.variants if v.id == variant_id), None)
        if not found:
            raise InvalidInput("This product option does not exist")
        return found

    def final_price(self, variant: Variant) -> int:
        base = self.price_minor if variant.price_minor is None else variant.price_minor
        return base * (100 - self.discount_percent) // 100


class OrderStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class PaymentStatus(StrEnum):
    UNPAID = "unpaid"
    PAID = "paid"
    REFUNDED = "refunded"


ORDER_TRANSITIONS: dict[OrderStatus, set[OrderStatus]] = {
    OrderStatus.PENDING: {OrderStatus.CONFIRMED, OrderStatus.CANCELLED},
    OrderStatus.CONFIRMED: {OrderStatus.SHIPPED, OrderStatus.CANCELLED},
    OrderStatus.SHIPPED: {OrderStatus.DELIVERED},
    OrderStatus.DELIVERED: set(),
    OrderStatus.CANCELLED: set(),
}


class CartItem(BaseModel):
    product_id: str
    variant_id: str
    quantity: int = Field(ge=1, le=1000)


class Cart(TenantEntity):
    """The id is the customer id."""

    items: list[CartItem] = Field(default_factory=list)


class CartUpdate(BaseModel):
    items: list[CartItem] = Field(max_length=50)


class DeliveryDetails(BaseModel):
    recipient: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=7, max_length=25)
    address: str = Field(min_length=5, max_length=500)
    city: str = Field("", max_length=80)
    notes: str = Field("", max_length=500)


class OrderLine(BaseModel):
    product_id: str
    variant_id: str
    name: str
    option: str
    quantity: int
    unit_price_minor: int


class Order(TenantEntity):
    customer_id: str
    lead_id: str | None = None
    number: str
    lines: list[OrderLine]
    subtotal_minor: int
    delivery_fee_minor: int
    total_minor: int
    currency: str
    delivery: DeliveryDetails
    payment_method: str = ""
    payment_status: PaymentStatus = PaymentStatus.UNPAID
    status: OrderStatus = OrderStatus.PENDING
    confirmed_at: datetime | None = None
    is_synthetic: bool = False


class OrderCreate(BaseModel):
    customer_id: str
    items: list[CartItem] = Field(min_length=1, max_length=50)
    delivery: DeliveryDetails
    delivery_fee_minor: int = Field(0, ge=0)
    payment_method: Annotated[str, Field(max_length=80)] = ""


class OrderUpdate(BaseModel):
    status: OrderStatus | None = None
    payment_status: PaymentStatus | None = None


class CatalogService:
    def __init__(
        self, store: DocumentStore, businesses: BusinessService, crm: CrmService, analytics: AnalyticsService,
        audit: AuditLog, events: EventPublisher, clock: Clock,
    ) -> None:
        self._store = store
        self._businesses = businesses
        self._crm = crm
        self._analytics = analytics
        self._audit = audit
        self._events = events
        self._now = clock
        self.products = TenantRepository(store, Product, "products")
        self.carts = TenantRepository(store, Cart, "carts")
        self.orders = TenantRepository(store, Order, "orders")

    # --- Products ---

    def save_product(self, ctx: TenantContext, request: ProductInput, product_id: str | None = None) -> Product:
        existing = self.products.get(ctx.business_id, product_id) if product_id else None
        if len({v.id for v in request.variants}) != len(request.variants):
            raise InvalidInput("Each product option needs its own id")
        now = self._now()
        product = Product(
            id=existing.id if existing else new_id(), business_id=ctx.business_id,
            currency=self._businesses.get(ctx.business_id).currency,
            created_at=existing.created_at if existing else now, updated_at=now,
            search_tokens=search_tokens(
                request.name, request.category, *(v.sku for v in request.variants),
                *(v.colour for v in request.variants),
            ),
            **plain(request),
        )
        self._store.set(self.products.path(ctx.business_id, product.id), plain(product))
        # Cached AI answers may quote the old price or stock.
        self._businesses.bump_knowledge(ctx.business_id)
        self._audit.record(ctx.business_id, ctx.uid, "product.saved", product.id)
        return product

    def list_products(
        self, business_id: str, *, search: str | None, category: str | None, limit: int, cursor: str | None
    ) -> ListPage[Product]:
        conditions = [Filter("active", "==", True)]
        if category:
            conditions.append(Filter("category", "==", category))
        if search:
            term = search_term(search)
            if not term:
                return ListPage(items=[])
            conditions.append(Filter("search_tokens", "array_contains", term))
        return self.products.list(business_id, conditions, limit=limit, cursor=cursor)

    def archive_product(self, ctx: TenantContext, product_id: str) -> None:
        """Soft delete: past orders still refer to the product."""
        self.products.patch(ctx.business_id, product_id, {"active": False})
        self._businesses.bump_knowledge(ctx.business_id)
        self._audit.record(ctx.business_id, ctx.uid, "product.archived", product_id)

    def relevant(self, business_id: str, text: str, limit: int = 8) -> list[Product]:
        """Products that match any word of a customer message, best match first."""
        found: dict[str, tuple[int, Product]] = {}
        words = {w for w in search_tokens(text) if len(w) >= 3}
        whole = [w for w in words if not any(o != w and o.startswith(w) for o in words)][:10]
        for word in whole:
            # Try the singular too: "shirts" should find "shirt".
            for term in {word, word.rstrip("s")}:
                if len(term) < 3:
                    continue
                page = self.products.list(
                    business_id, [Filter("active", "==", True), Filter("search_tokens", "array_contains", term)],
                    limit=limit,
                )
                for product in page.items:
                    hits = found.get(product.id, (0, product))[0]
                    found[product.id] = (hits + 1, product)
        ranked = sorted(found.values(), key=lambda pair: pair[0], reverse=True)
        return [product for _, product in ranked[:limit]]

    # --- Cart ---

    def save_cart(self, business_id: str, customer_id: str, request: CartUpdate) -> Cart:
        self._crm.customers.get(business_id, customer_id)
        for item in request.items:
            self.products.get(business_id, item.product_id).variant(item.variant_id)
        cart = Cart(id=customer_id, business_id=business_id, items=request.items, updated_at=self._now())
        self._store.set(self.carts.path(business_id, customer_id), plain(cart))
        return cart

    # --- Orders ---

    def create_order(self, ctx: TenantContext, request: OrderCreate) -> Order:
        business = self._businesses.get(ctx.business_id)
        customer = self._crm.customers.get(ctx.business_id, request.customer_id)
        lines = []
        for item in request.items:
            product = self.products.get(ctx.business_id, item.product_id)
            if not product.active:
                raise InvalidInput(f"{product.name} is no longer available")
            variant = product.variant(item.variant_id)
            lines.append(
                OrderLine(
                    product_id=product.id, variant_id=variant.id, name=product.name, option=variant.label,
                    quantity=item.quantity, unit_price_minor=product.final_price(variant),
                )
            )
        subtotal = sum(line.quantity * line.unit_price_minor for line in lines)
        now = self._now()
        order_id = new_id()
        order = Order(
            id=order_id, business_id=ctx.business_id, customer_id=customer.id, lead_id=customer.active_lead_id,
            number=f"{business.local(now):%y%m%d}-{order_id[:6].upper()}", lines=lines,
            subtotal_minor=subtotal, delivery_fee_minor=request.delivery_fee_minor,
            total_minor=subtotal + request.delivery_fee_minor, currency=business.currency,
            delivery=request.delivery, payment_method=request.payment_method,
            is_synthetic=customer.is_synthetic, created_at=now, updated_at=now,
        )
        self.orders.create(order)
        self.carts.delete(ctx.business_id, customer.id)
        self._audit.record(ctx.business_id, ctx.uid, "order.created", order.id)
        return order

    def update_order(self, ctx: TenantContext, order_id: str, request: OrderUpdate) -> Order:
        if request.payment_status:
            self._set_payment(ctx, order_id, request.payment_status)
        if request.status:
            self._set_status(ctx, order_id, request.status)
        return self.orders.get(ctx.business_id, order_id)

    def _set_payment(self, ctx: TenantContext, order_id: str, status: PaymentStatus) -> None:
        """Records a payment that happened elsewhere. It never moves money."""
        order = self.orders.get(ctx.business_id, order_id)
        if order.payment_status == status:
            return
        if status == PaymentStatus.REFUNDED and order.payment_status != PaymentStatus.PAID:
            raise Conflict("Only a paid order can be marked as refunded")
        self.orders.patch(ctx.business_id, order_id, {"payment_status": status})
        self._audit.record(
            ctx.business_id, ctx.uid, "order.payment", order_id, {"from": order.payment_status, "to": status}
        )

    def _set_status(self, ctx: TenantContext, order_id: str, status: OrderStatus) -> None:
        """Move stock and status together: stock leaves on confirmation and returns on cancellation."""
        order_path = self.orders.path(ctx.business_id, order_id)
        now = self._now()

        def move(tx: Transaction) -> tuple[Order, bool]:
            data = tx.get(order_path)
            if not data:
                raise NotFound("Order not found")
            order = Order.model_validate(data)
            if order.status == status:
                return order, False
            if status not in ORDER_TRANSITIONS[order.status]:
                raise Conflict(f"An order cannot go from {order.status.value} to {status.value}")
            restock = status == OrderStatus.CANCELLED and order.status == OrderStatus.CONFIRMED
            direction = -1 if status == OrderStatus.CONFIRMED else 1 if restock else 0
            products: dict[str, Product] = {}
            if direction:
                for product_id in {line.product_id for line in order.lines}:
                    found = tx.get(self.products.path(ctx.business_id, product_id))
                    if found:
                        products[product_id] = Product.model_validate(found)
                for line in order.lines:
                    product = products.get(line.product_id)
                    variant = next((v for v in product.variants if v.id == line.variant_id), None) if product else None
                    if not variant:
                        if direction < 0:
                            raise Conflict(f"{line.name} is no longer available")
                        continue
                    variant.stock += direction * line.quantity
                    if variant.stock < 0:
                        raise Conflict(f"Not enough stock for {line.name} {line.option}".strip())
            for product in products.values():
                tx.update(
                    self.products.path(ctx.business_id, product.id),
                    {"variants": plain(product.variants), "updated_at": now},
                )
            changes = {"status": status.value, "updated_at": now}
            if status == OrderStatus.CONFIRMED:
                changes["confirmed_at"] = now
            tx.update(order_path, changes)
            return order, True

        order, changed = self._store.run_transaction(move)
        if not changed:
            return
        self._audit.record(
            ctx.business_id, ctx.uid, "order.status", order_id, {"from": order.status, "to": status}
        )
        if status == OrderStatus.CONFIRMED:
            self._businesses.bump_knowledge(ctx.business_id)
            self._confirmed(ctx, order)
        elif status == OrderStatus.CANCELLED and order.status == OrderStatus.CONFIRMED:
            self._businesses.bump_knowledge(ctx.business_id)
            self._record_revenue(order, "order-cancelled", -1)

    def _record_revenue(self, order: Order, key: str, sign: int) -> None:
        lead = self._crm.leads.find(order.business_id, order.lead_id) if order.lead_id else None
        self._analytics.record(
            order.business_id, f"{key}:{order.id}",
            {"orders": sign, "revenue_minor": sign * order.total_minor},
            source=lead.source.value if lead else None, ad_id=lead.ad_id if lead else None,
            agent=lead.assigned_to if lead else None,
        )

    def _confirmed(self, ctx: TenantContext, order: Order) -> None:
        self._record_revenue(order, "order-confirmed", 1)
        conversation_id = None
        if order.lead_id and (lead := self._crm.leads.find(ctx.business_id, order.lead_id)):
            conversation_id = lead.conversation_id
            self._crm.change_status(ctx.business_id, lead.id, LeadStatus.CONVERTED, ctx.uid)
            self._crm.log(ctx.business_id, lead.id, "order", f"Order {order.number} confirmed", ctx.uid)
        self._events.publish(
            DomainEvent(
                key=f"order:{order.id}", type=Trigger.ORDER_CONFIRMED, business_id=ctx.business_id,
                lead_id=order.lead_id, customer_id=order.customer_id, conversation_id=conversation_id,
                data={"order_id": order.id, "order_number": order.number},
            )
        )

    def forget_customer(self, business_id: str, customer_id: str) -> None:
        """Keep orders for accounting, but remove the customer's personal details."""
        self._store.delete(doc_path(self.carts.collection(business_id), customer_id))
        for order in self.orders.all(business_id, [Filter("customer_id", "==", customer_id)]):
            erased = DeliveryDetails(recipient="Deleted", phone="0000000", address="Deleted")
            self.orders.patch(business_id, order.id, {"delivery": erased, "customer_id": "deleted"})
