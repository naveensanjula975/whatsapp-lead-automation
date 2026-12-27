"""Plans, subscriptions, usage metering and the payment-provider port."""

from datetime import datetime
from enum import StrEnum
from typing import Protocol

from pydantic import BaseModel, Field

from app.core.errors import AppError, Conflict, NotFound, PlanLimitReached
from app.core.util import Clock
from app.platform.repository import Entity, TenantEntity, TenantRepository, plain
from app.platform.store import DocumentStore, Increment, doc_path


class Metric(StrEnum):
    WHATSAPP_NUMBERS = "whatsapp_numbers"
    TEAM_MEMBERS = "team_members"
    MONTHLY_MESSAGES = "monthly_messages"
    MONTHLY_AI_TOKENS = "monthly_ai_tokens"
    AUTOMATIONS = "automations"
    KNOWLEDGE_BYTES = "knowledge_bytes"


class PlanId(StrEnum):
    STARTER = "starter"
    PROFESSIONAL = "professional"
    BUSINESS = "business"
    ENTERPRISE = "enterprise"


class Plan(BaseModel):
    """A limit of None means unlimited. Prices are set with the payment provider, not here."""

    id: PlanId
    name: str
    limits: dict[Metric, int | None]
    features: list[str] = Field(default_factory=list)


def _limits(
    numbers: int | None, team: int | None, messages: int | None, tokens: int | None,
    automations: int | None, knowledge_mb: int | None,
) -> dict[Metric, int | None]:
    return {
        Metric.WHATSAPP_NUMBERS: numbers,
        Metric.TEAM_MEMBERS: team,
        Metric.MONTHLY_MESSAGES: messages,
        Metric.MONTHLY_AI_TOKENS: tokens,
        Metric.AUTOMATIONS: automations,
        Metric.KNOWLEDGE_BYTES: None if knowledge_mb is None else knowledge_mb * 1024 * 1024,
    }


# Example limits. Override per business through Subscription.limit_overrides.
PLANS: dict[PlanId, Plan] = {
    PlanId.STARTER: Plan(
        id=PlanId.STARTER, name="Starter", limits=_limits(1, 3, 2_000, 1_000_000, 3, 20),
        features=["inbox", "crm", "ai_replies"],
    ),
    PlanId.PROFESSIONAL: Plan(
        id=PlanId.PROFESSIONAL, name="Professional", limits=_limits(2, 10, 10_000, 5_000_000, 20, 100),
        features=["inbox", "crm", "ai_replies", "campaign_analytics", "website_import"],
    ),
    PlanId.BUSINESS: Plan(
        id=PlanId.BUSINESS, name="Business", limits=_limits(5, 30, 50_000, 25_000_000, 100, 500),
        features=["inbox", "crm", "ai_replies", "campaign_analytics", "website_import", "lead_forms"],
    ),
    PlanId.ENTERPRISE: Plan(
        id=PlanId.ENTERPRISE, name="Enterprise", limits=_limits(None, None, None, None, None, None),
        features=["inbox", "crm", "ai_replies", "campaign_analytics", "website_import", "lead_forms"],
    ),
}


class SubscriptionStatus(StrEnum):
    TRIALING = "trialing"
    ACTIVE = "active"
    PAST_DUE = "past_due"
    CANCELLED = "cancelled"


class Subscription(Entity):
    """The id is the business id."""

    plan: PlanId = PlanId.STARTER
    status: SubscriptionStatus = SubscriptionStatus.TRIALING
    trial_ends_at: datetime | None = None
    limit_overrides: dict[Metric, int | None] = Field(default_factory=dict)
    feature_flags: dict[str, bool] = Field(default_factory=dict)

    def limit(self, metric: Metric) -> int | None:
        if metric in self.limit_overrides:
            return self.limit_overrides[metric]
        return PLANS[self.plan].limits[metric]

    def has_feature(self, feature: str) -> bool:
        return self.feature_flags.get(feature, feature in PLANS[self.plan].features)

    def usable(self, now: datetime) -> bool:
        if self.status == SubscriptionStatus.TRIALING:
            return self.trial_ends_at is None or self.trial_ends_at > now
        return self.status in (SubscriptionStatus.ACTIVE, SubscriptionStatus.PAST_DUE)


class Invoice(TenantEntity):
    number: str
    amount_minor: int
    currency: str
    status: str
    provider: str
    hosted_url: str | None = None


class Usage(BaseModel):
    period: str
    subscription: Subscription
    plan: Plan
    used: dict[Metric, int]
    limits: dict[Metric, int | None]


class PaymentProvider(Protocol):
    name: str

    def create_checkout(self, business_id: str, plan: PlanId, return_url: str) -> str:
        """Return a hosted checkout URL."""
        ...


class NoPaymentProvider:
    """The default until a real payment provider is chosen. It never takes money."""

    name = "none"

    def create_checkout(self, business_id: str, plan: PlanId, return_url: str) -> str:
        raise Conflict("Online payment is not set up. Contact support to change your plan.")


class BillingService:
    def __init__(self, store: DocumentStore, payments: PaymentProvider, clock: Clock) -> None:
        self._store = store
        self._now = clock
        self.payments = payments
        self.invoices = TenantRepository(store, Invoice, "invoices")

    def subscription(self, business_id: str) -> Subscription:
        data = self._store.get(doc_path("subscriptions", business_id))
        if not data:
            raise NotFound("Subscription not found")
        return Subscription.model_validate(data)

    def update_subscription(
        self, business_id: str, *, plan: PlanId | None = None, status: SubscriptionStatus | None = None,
        limit_overrides: dict[Metric, int | None] | None = None, feature_flags: dict[str, bool] | None = None,
    ) -> Subscription:
        changes = {
            "plan": plan, "status": status, "limit_overrides": limit_overrides, "feature_flags": feature_flags,
        }
        present = {k: plain(v) for k, v in changes.items() if v is not None}
        self.subscription(business_id)
        self._store.update(doc_path("subscriptions", business_id), {**present, "updated_at": self._now()})
        return self.subscription(business_id)

    def period(self) -> str:
        return self._now().strftime("%Y-%m")

    def _usage_path(self, business_id: str) -> str:
        return doc_path(f"{doc_path('businesses', business_id)}/usage_records", self.period())

    def used(self, business_id: str, metric: Metric) -> int:
        data = self._store.get(self._usage_path(business_id)) or {}
        return int(data.get(metric.value, 0))

    def meter(self, business_id: str, metric: Metric, amount: int) -> None:
        self._store.set(
            self._usage_path(business_id),
            {
                "period": self.period(), "business_id": business_id,
                metric.value: Increment(amount), "updated_at": self._now(),
            },
            merge=True,
        )

    def require_active(self, business_id: str) -> Subscription:
        subscription = self.subscription(business_id)
        if not subscription.usable(self._now()):
            raise PlanLimitReached("The subscription is not active", code="subscription_inactive")
        return subscription

    def require_capacity(self, business_id: str, metric: Metric, current: int, adding: int = 1) -> None:
        """For things that are counted, such as team members or phone numbers."""
        limit = self.require_active(business_id).limit(metric)
        if limit is not None and current + adding > limit:
            raise PlanLimitReached(
                f"Your plan allows {limit} {metric.value.replace('_', ' ')}",
                details={"metric": metric.value, "limit": limit, "used": current},
            )

    def require_usage(self, business_id: str, metric: Metric) -> None:
        """For things metered each month, such as messages and AI tokens."""
        self.require_capacity(business_id, metric, self.used(business_id, metric))

    def has_usage(self, business_id: str, metric: Metric) -> bool:
        try:
            self.require_usage(business_id, metric)
        except AppError:
            return False
        return True

    def require_feature(self, business_id: str, feature: str) -> None:
        if not self.require_active(business_id).has_feature(feature):
            raise PlanLimitReached("Your plan does not include this feature", details={"feature": feature})

    def usage(self, business_id: str, counted: dict[Metric, int]) -> Usage:
        subscription = self.subscription(business_id)
        metered = {
            m: self.used(business_id, m) for m in (Metric.MONTHLY_MESSAGES, Metric.MONTHLY_AI_TOKENS)
        }
        return Usage(
            period=self.period(),
            subscription=subscription,
            plan=PLANS[subscription.plan],
            used={**counted, **metered},
            limits={m: subscription.limit(m) for m in Metric},
        )
