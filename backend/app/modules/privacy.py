"""Customer data export and deletion across every module, on request or after a retention period."""

from datetime import datetime, timedelta
from typing import Any

from app.core.logging import get_logger
from app.core.util import Clock
from app.modules.audit import AuditLog
from app.modules.automation.models import Appointment
from app.modules.automation.scheduler import FollowupScheduler
from app.modules.businesses.service import BusinessService
from app.modules.catalog import CatalogService, OrderStatus
from app.modules.crm.models import Customer
from app.modules.crm.service import CrmService
from app.modules.identity.models import TenantContext
from app.modules.messaging.conversations import ConversationService
from app.platform.queue import TaskQueue
from app.platform.repository import TenantRepository
from app.platform.store import DocumentStore, Filter, doc_path

log = get_logger("privacy")
SYSTEM = "system"
RETENTION_FIELD = "privacy.delete_inactive_after_days"
# For each business and day. Anything above this waits for the next day.
MAX_CANDIDATES = 5000
_UNFINISHED = {OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.SHIPPED}


class PrivacyService:
    def __init__(
        self, store: DocumentStore, queue: TaskQueue, businesses: BusinessService, crm: CrmService,
        conversations: ConversationService, catalog: CatalogService, scheduler: FollowupScheduler,
        audit: AuditLog, clock: Clock,
    ) -> None:
        self._store = store
        self._queue = queue
        self._businesses = businesses
        self._crm = crm
        self._conversations = conversations
        self._catalog = catalog
        self._scheduler = scheduler
        self._audit = audit
        self._now = clock
        self._appointments = TenantRepository(store, Appointment, "appointments")

    # --- On request ---

    def export(self, ctx: TenantContext, customer_id: str) -> dict[str, Any]:
        """Everything stored about one customer, ready to hand over as JSON."""
        customer = self._crm.customers.get(ctx.business_id, customer_id)
        own = [Filter("customer_id", "==", customer_id)]
        hidden = {"search_tokens"}

        def dump(repo: Any) -> list[dict[str, Any]]:
            rows = repo.all(ctx.business_id, own, maximum=50_000)
            return [r.model_dump(mode="json", exclude=hidden) for r in rows]

        self._audit.record(ctx.business_id, ctx.uid, "customer.exported", customer_id)
        return {
            "customer": customer.model_dump(mode="json", exclude=hidden),
            "leads": dump(self._crm.leads),
            "activities": dump(self._crm.activities),
            "conversations": dump(self._conversations.repo),
            "messages": dump(self._conversations.messages),
            "orders": dump(self._catalog.orders),
            "appointments": dump(self._appointments),
        }

    def delete(self, ctx: TenantContext, customer_id: str) -> None:
        self._crm.customers.get(ctx.business_id, customer_id)
        self._erase(ctx.business_id, customer_id, ctx.uid)

    def _erase(self, business_id: str, customer_id: str, actor: str) -> None:
        """Erase a customer. The customer record goes last, so a failed run can be repeated."""
        own = [Filter("customer_id", "==", customer_id)]
        runs = f"{doc_path('businesses', business_id)}/ai_runs"
        for message in self._conversations.messages.all(business_id, own, maximum=100_000):
            self._store.delete(doc_path(runs, message.id))
        self._scheduler.forget_customer(business_id, customer_id)
        for appointment in self._appointments.all(business_id, own):
            self._appointments.delete(business_id, appointment.id)
        self._conversations.forget_customer(business_id, customer_id)
        self._catalog.forget_customer(business_id, customer_id)
        self._crm.forget_customer(business_id, customer_id)
        self._audit.record(business_id, actor, "customer.deleted", customer_id)

    # --- After the retention period ---

    def queue_retention(self) -> None:
        """Queue one task per business that has set a retention period."""
        cursor: str | None = None
        while True:
            page = self._store.query(
                "businesses", [Filter(RETENTION_FIELD, ">", 0)], order_by=RETENTION_FIELD, limit=300, cursor=cursor
            )
            for row in page.items:
                self._queue.enqueue("privacy.expire", {"business_id": row.id})
            cursor = page.next_cursor
            if not cursor:
                return

    def _cutoff(self, business_id: str) -> datetime | None:
        days = self._businesses.get(business_id).privacy.delete_inactive_after_days
        return self._now() - timedelta(days=days) if days else None

    def expire(self, business_id: str) -> int:
        """Queue one task per customer who has not written since the cutoff."""
        cutoff = self._cutoff(business_id)
        if cutoff is None:
            return 0
        # Leads added by hand may never have written. Range queries leave out empty fields.
        found = [
            *self._candidates(business_id, [Filter("last_inbound_at", "<=", cutoff)], "last_inbound_at"),
            *self._candidates(
                business_id, [Filter("last_inbound_at", "==", None), Filter("created_at", "<=", cutoff)], "created_at"
            ),
        ][:MAX_CANDIDATES]
        # Queue only after reading: deleting a customer would break the cursor that points at it.
        for customer_id in found:
            self._queue.enqueue("privacy.expire_customer", {"business_id": business_id, "customer_id": customer_id})
        log.info("retention_checked", business_id=business_id, candidates=len(found))
        return len(found)

    def _candidates(self, business_id: str, filters: list[Filter], order_by: str) -> list[str]:
        """Longest inactive first."""
        ids: list[str] = []
        cursor: str | None = None
        while len(ids) < MAX_CANDIDATES:
            page = self._crm.customers.list(
                business_id, filters, order_by=order_by, descending=False, limit=300, cursor=cursor
            )
            ids.extend(customer.id for customer in page.items)
            cursor = page.next_cursor
            if not cursor:
                break
        return ids

    def expire_customer(self, business_id: str, customer_id: str) -> bool:
        """Check again, because the customer or the setting may have changed since the task was queued."""
        cutoff = self._cutoff(business_id)
        customer = self._crm.customers.find(business_id, customer_id)
        if cutoff is None or customer is None or self._in_use(customer, cutoff):
            return False
        self._erase(business_id, customer_id, SYSTEM)
        return True

    def _in_use(self, customer: Customer, cutoff: datetime) -> bool:
        """Whether anything happened after the cutoff, or an order still has to be completed."""
        business_id = customer.business_id
        own = [Filter("customer_id", "==", customer.id)]
        orders = self._catalog.orders.all(business_id, own)
        if any(order.status in _UNFINISHED for order in orders):
            return True
        moments = [
            customer.last_inbound_at or customer.created_at,
            *(order.updated_at for order in orders),
            *(c.last_message_at for c in self._conversations.repo.all(business_id, own)),
            *(lead.last_interaction_at for lead in self._crm.leads.all(business_id, own)),
            *(entry.created_at for entry in self._crm.activities.all(business_id, own)),
            *(a.starts_at for a in self._appointments.all(business_id, own) if not a.cancelled),
        ]
        return max(moments) > cutoff
