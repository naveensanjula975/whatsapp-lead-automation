"""Business lifecycle and settings."""

from datetime import timedelta

from pydantic import BaseModel

from app.core.errors import Conflict, Forbidden, NotFound
from app.core.util import Clock
from app.modules.audit import AuditLog
from app.modules.billing.service import Subscription
from app.modules.businesses.models import Business, BusinessCreate, BusinessUpdate
from app.modules.identity.models import Membership, Permission, Principal, Role, TenantContext
from app.modules.identity.service import membership_path
from app.platform.repository import plain
from app.platform.store import Data, DocumentStore, Filter, Increment, Transaction, doc_path

TRIAL_DAYS = 14
MAX_OWNED_BUSINESSES = 5


class BusinessService:
    def __init__(self, store: DocumentStore, audit: AuditLog, clock: Clock) -> None:
        self._store = store
        self._audit = audit
        self._now = clock

    def get(self, business_id: str) -> Business:
        data = self._store.get(doc_path("businesses", business_id))
        if not data:
            raise NotFound("Business not found")
        return Business.model_validate(data)

    def create(self, principal: Principal, request: BusinessCreate) -> Business:
        owned = self._store.count(
            "memberships",
            [
                Filter("uid", "==", principal.uid),
                Filter("role", "==", Role.OWNER.value),
                Filter("active", "==", True),
            ],
        )
        if owned >= MAX_OWNED_BUSINESSES:
            raise Conflict(f"You can own up to {MAX_OWNED_BUSINESSES} businesses")
        now = self._now()
        business = Business(**request.model_dump(), created_at=now, updated_at=now)
        owner = Membership(
            id=f"{business.id}_{principal.uid}",
            business_id=business.id,
            uid=principal.uid,
            role=Role.OWNER,
            email=principal.email,
            name=principal.name,
            created_at=now,
            updated_at=now,
        )
        subscription = Subscription(
            id=business.id, trial_ends_at=now + timedelta(days=TRIAL_DAYS), created_at=now, updated_at=now
        )

        def write(tx: Transaction) -> None:
            tx.create(doc_path("businesses", business.id), plain(business))
            tx.create(membership_path(business.id, principal.uid), plain(owner))
            tx.create(doc_path("subscriptions", business.id), plain(subscription))

        self._store.run_transaction(write)
        self._audit.record(business.id, principal.uid, "business.created", business.id)
        return business

    def update(self, ctx: TenantContext, request: BusinessUpdate) -> Business:
        if request.privacy is not None and not ctx.can(Permission.CUSTOMERS_DELETE):
            # A retention period deletes customers, so it needs the same permission as deleting one.
            raise Forbidden("Your role does not allow this")
        current = self.get(ctx.business_id)
        changes: Data = {}
        for name in request.model_fields_set:
            value = getattr(request, name)
            if value is None:
                continue
            if isinstance(value, BaseModel):
                # Firestore replaces a whole map, so keep the nested settings that were not sent.
                sent = {field: getattr(value, field) for field in value.model_fields_set}
                value = getattr(current, name).model_copy(update=sent)
            changes[name] = value
        if changes:
            # Profile facts feed AI replies, so cached answers must be invalidated.
            self.patch(ctx.business_id, {**changes, "knowledge_version": Increment(1)})
            self._audit.record(
                ctx.business_id, ctx.uid, "business.updated", ctx.business_id, {"fields": sorted(changes)}
            )
        return self.get(ctx.business_id)

    def patch(self, business_id: str, changes: Data) -> None:
        self._store.update(
            doc_path("businesses", business_id), {**plain(changes), "updated_at": self._now()}
        )

    def bump_knowledge(self, business_id: str) -> None:
        self.patch(business_id, {"knowledge_version": Increment(1)})

    def with_trigger(self, trigger: str) -> list[Business]:
        """Active businesses that have a live automation for this trigger."""
        rows: list[Business] = []
        cursor: str | None = None
        while True:
            page = self._store.query(
                "businesses",
                [Filter("active_triggers", "array_contains", trigger), Filter("status", "==", "active")],
                limit=300,
                cursor=cursor,
            )
            rows.extend(Business.model_validate(d.data) for d in page.items)
            cursor = page.next_cursor
            if not cursor:
                return rows
