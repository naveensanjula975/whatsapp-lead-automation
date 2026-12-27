"""Customer data export and deletion across every module."""

from typing import Any

from app.modules.audit import AuditLog
from app.modules.automation.models import Appointment
from app.modules.automation.scheduler import FollowupScheduler
from app.modules.catalog import CatalogService
from app.modules.crm.service import CrmService
from app.modules.identity.models import TenantContext
from app.modules.messaging.conversations import ConversationService
from app.platform.repository import TenantRepository
from app.platform.store import DocumentStore, Filter, doc_path


class PrivacyService:
    def __init__(
        self, store: DocumentStore, crm: CrmService, conversations: ConversationService,
        catalog: CatalogService, scheduler: FollowupScheduler, audit: AuditLog,
    ) -> None:
        self._store = store
        self._crm = crm
        self._conversations = conversations
        self._catalog = catalog
        self._scheduler = scheduler
        self._audit = audit
        self._appointments = TenantRepository(store, Appointment, "appointments")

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
        """Erase a customer. The customer record goes last, so a failed run can be repeated."""
        self._crm.customers.get(ctx.business_id, customer_id)
        own = [Filter("customer_id", "==", customer_id)]
        runs = f"{doc_path('businesses', ctx.business_id)}/ai_runs"
        for message in self._conversations.messages.all(ctx.business_id, own, maximum=100_000):
            self._store.delete(doc_path(runs, message.id))
        self._scheduler.forget_customer(ctx.business_id, customer_id)
        for appointment in self._appointments.all(ctx.business_id, own):
            self._appointments.delete(ctx.business_id, appointment.id)
        self._conversations.forget_customer(ctx.business_id, customer_id)
        self._catalog.forget_customer(ctx.business_id, customer_id)
        self._crm.forget_customer(ctx.business_id, customer_id)
        self._audit.record(ctx.business_id, ctx.uid, "customer.deleted", customer_id)
