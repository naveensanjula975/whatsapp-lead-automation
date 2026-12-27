"""Products, carts and orders."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import Cursor, Limit, Services, requires
from app.modules.catalog import (
    Cart,
    CartUpdate,
    Order,
    OrderCreate,
    OrderStatus,
    OrderUpdate,
    Product,
    ProductInput,
)
from app.modules.identity.models import Permission, TenantContext
from app.platform.repository import ListPage
from app.platform.store import Filter

router = APIRouter(prefix="/businesses/{business_id}")

Reader = Annotated[TenantContext, Depends(requires(Permission.CATALOG_READ))]
Editor = Annotated[TenantContext, Depends(requires(Permission.CATALOG_WRITE))]
Seller = Annotated[TenantContext, Depends(requires(Permission.ORDERS_WRITE))]


@router.get("/products", tags=["products"])
def list_products(
    ctx: Reader, c: Services, search: Annotated[str | None, Query(max_length=100)] = None,
    category: Annotated[str | None, Query(max_length=80)] = None, limit: Limit = 50, cursor: Cursor = None,
) -> ListPage[Product]:
    return c.catalog.list_products(
        ctx.business_id, search=search, category=category, limit=limit, cursor=cursor
    )


@router.post("/products", status_code=status.HTTP_201_CREATED, tags=["products"])
def create_product(request: ProductInput, ctx: Editor, c: Services) -> Product:
    return c.catalog.save_product(ctx, request)


@router.get("/products/{product_id}", tags=["products"])
def get_product(product_id: str, ctx: Reader, c: Services) -> Product:
    return c.catalog.products.get(ctx.business_id, product_id)


@router.put("/products/{product_id}", tags=["products"])
def update_product(product_id: str, request: ProductInput, ctx: Editor, c: Services) -> Product:
    return c.catalog.save_product(ctx, request, product_id)


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["products"])
def archive_product(product_id: str, ctx: Editor, c: Services) -> None:
    c.catalog.archive_product(ctx, product_id)


@router.get("/customers/{customer_id}/cart", tags=["orders"])
def get_cart(customer_id: str, ctx: Seller, c: Services) -> Cart:
    c.crm.customers.get(ctx.business_id, customer_id)
    return c.catalog.carts.find(ctx.business_id, customer_id) or Cart(
        id=customer_id, business_id=ctx.business_id
    )


@router.put("/customers/{customer_id}/cart", tags=["orders"])
def save_cart(customer_id: str, request: CartUpdate, ctx: Seller, c: Services) -> Cart:
    return c.catalog.save_cart(ctx.business_id, customer_id, request)


@router.get("/orders", tags=["orders"])
def list_orders(
    ctx: Reader, c: Services, order_status: Annotated[OrderStatus | None, Query(alias="status")] = None,
    customer_id: Annotated[str | None, Query(max_length=60)] = None, limit: Limit = 50, cursor: Cursor = None,
) -> ListPage[Order]:
    conditions = []
    if order_status:
        conditions.append(Filter("status", "==", order_status.value))
    if customer_id:
        conditions.append(Filter("customer_id", "==", customer_id))
    return c.catalog.orders.list(ctx.business_id, conditions, limit=limit, cursor=cursor)


@router.post("/orders", status_code=status.HTTP_201_CREATED, tags=["orders"])
def create_order(request: OrderCreate, ctx: Seller, c: Services) -> Order:
    """Prices come from the catalogue, never from the request."""
    return c.catalog.create_order(ctx, request)


@router.get("/orders/{order_id}", tags=["orders"])
def get_order(order_id: str, ctx: Reader, c: Services) -> Order:
    return c.catalog.orders.get(ctx.business_id, order_id)


@router.patch("/orders/{order_id}", tags=["orders"])
def update_order(order_id: str, request: OrderUpdate, ctx: Seller, c: Services) -> Order:
    return c.catalog.update_order(ctx, order_id, request)
