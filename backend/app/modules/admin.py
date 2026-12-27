"""Platform administration. It deliberately gives no access to customer conversations."""

from typing import Any

from pydantic import BaseModel

from app.config import Settings
from app.core.errors import Conflict, NotFound
from app.core.util import Clock
from app.modules.audit import AuditLog, PlatformAuditEntry
from app.modules.billing.service import (
    BillingService,
    Metric,
    PlanId,
    Subscription,
    SubscriptionStatus,
)
from app.modules.businesses.models import Business
from app.modules.businesses.service import BusinessService
from app.modules.identity.models import User
from app.modules.identity.service import AuthProvider
from app.platform.cache import HEARTBEAT_KEY, Cache
from app.platform.repository import ListPage
from app.platform.store import DocumentStore, Filter, doc_path


class PlatformOverview(BaseModel):
    businesses: int
    suspended_businesses: int
    users: int
    subscriptions: dict[str, int]
    plans: dict[str, int]


class IntegrationHealth(BaseModel):
    redis: bool
    background_work: bool
    pending_webhooks: int
    failed_webhooks: int
    dead_letters: int
    whatsapp_provider: str
    ai_provider: str
    embedding_provider: str
    marketing_provider: str


class BusinessSummary(BaseModel):
    """Account facts only."""

    id: str
    name: str
    industry: str
    status: str
    is_demo: bool
    healthcare_review_approved: bool
    subscription: Subscription


class BusinessAdminUpdate(BaseModel):
    suspended: bool | None = None
    healthcare_review_approved: bool | None = None


class SubscriptionAdminUpdate(BaseModel):
    plan: PlanId | None = None
    status: SubscriptionStatus | None = None
    limit_overrides: dict[Metric, int | None] | None = None
    feature_flags: dict[str, bool] | None = None


class DeadLetter(BaseModel):
    id: str
    task: str
    reference: dict[str, Any]
    error: str
    created_at: Any


class AdminService:
    def __init__(
        self, store: DocumentStore, businesses: BusinessService, billing: BillingService, audit: AuditLog,
        auth: AuthProvider, cache: Cache, settings: Settings, clock: Clock,
    ) -> None:
        self._store = store
        self._businesses = businesses
        self._billing = billing
        self._audit = audit
        self._auth = auth
        self._cache = cache
        self._settings = settings
        self._now = clock

    def overview(self) -> PlatformOverview:
        count = self._store.count
        return PlatformOverview(
            businesses=count("businesses"),
            suspended_businesses=count("businesses", [Filter("status", "==", "suspended")]),
            users=count("users"),
            subscriptions={
                s.value: count("subscriptions", [Filter("status", "==", s.value)]) for s in SubscriptionStatus
            },
            plans={p.value: count("subscriptions", [Filter("plan", "==", p.value)]) for p in PlanId},
        )

    def health(self) -> IntegrationHealth:
        return IntegrationHealth(
            redis=self._cache.ping(),
            background_work=self._cache.get(HEARTBEAT_KEY) is not None,
            pending_webhooks=self._store.count("webhook_events", [Filter("status", "==", "pending")]),
            failed_webhooks=self._store.count("webhook_events", [Filter("status", "==", "dead")]),
            dead_letters=self._store.count("dead_letters"),
            whatsapp_provider=self._settings.whatsapp_provider, ai_provider=self._settings.ai_provider,
            embedding_provider=self._settings.embedding_provider,
            marketing_provider=self._settings.marketing_provider,
        )

    def _summary(self, business: Business) -> BusinessSummary:
        fields = {"id", "name", "industry", "status", "is_demo", "healthcare_review_approved"}
        return BusinessSummary(
            **business.model_dump(include=fields), subscription=self._billing.subscription(business.id)
        )

    def list_businesses(self, cursor: str | None) -> ListPage[BusinessSummary]:
        page = self._store.query("businesses", order_by="created_at", descending=True, limit=50, cursor=cursor)
        rows = [self._summary(Business.model_validate(d.data)) for d in page.items]
        return ListPage(items=rows, next_cursor=page.next_cursor)

    def update_business(self, actor: str, business_id: str, request: BusinessAdminUpdate) -> BusinessSummary:
        self._businesses.get(business_id)
        changes: dict[str, Any] = {}
        if request.suspended is not None:
            changes["status"] = "suspended" if request.suspended else "active"
        if request.healthcare_review_approved is not None:
            changes["healthcare_review_approved"] = request.healthcare_review_approved
        if changes:
            self._businesses.patch(business_id, changes)
            self._audit.record_platform(actor, "business.updated", business_id, changes)
        return self._summary(self._businesses.get(business_id))

    def update_subscription(self, actor: str, business_id: str, request: SubscriptionAdminUpdate) -> Subscription:
        subscription = self._billing.update_subscription(
            business_id, plan=request.plan, status=request.status, limit_overrides=request.limit_overrides,
            feature_flags=request.feature_flags,
        )
        self._audit.record_platform(
            actor, "subscription.updated", business_id, request.model_dump(exclude_none=True)
        )
        return subscription

    def list_users(self, cursor: str | None) -> ListPage[User]:
        page = self._store.query("users", order_by="created_at", descending=True, limit=50, cursor=cursor)
        return ListPage(items=[User.model_validate(d.data) for d in page.items], next_cursor=page.next_cursor)

    def set_user_disabled(self, actor: str, uid: str, disabled: bool) -> User:
        if uid == actor:
            raise Conflict("You cannot disable your own account")
        path = doc_path("users", uid)
        data = self._store.get(path)
        if not data:
            raise NotFound("User not found")
        self._auth.set_disabled(uid, disabled)
        self._store.update(path, {"disabled": disabled, "updated_at": self._now()})
        self._audit.record_platform(actor, "user.disabled" if disabled else "user.enabled", uid)
        return User.model_validate({**data, "disabled": disabled})

    def logs(self, cursor: str | None) -> ListPage[PlatformAuditEntry]:
        page = self._store.query(
            "platform_audit_logs", order_by="created_at", descending=True, limit=50, cursor=cursor
        )
        rows = [PlatformAuditEntry.model_validate(d.data) for d in page.items]
        return ListPage(items=rows, next_cursor=page.next_cursor)

    def dead_letters(self, cursor: str | None) -> ListPage[DeadLetter]:
        page = self._store.query("dead_letters", order_by="created_at", descending=True, limit=50, cursor=cursor)
        return ListPage(items=[DeadLetter.model_validate(d.data) for d in page.items], next_cursor=page.next_cursor)
