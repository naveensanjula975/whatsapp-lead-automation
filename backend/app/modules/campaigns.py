"""Advertisement attribution, enrichment, spend and Facebook Lead Forms."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field, SecretStr, ValidationError

from app.core.errors import Conflict, InvalidInput
from app.core.logging import get_logger
from app.core.util import Clock
from app.modules.analytics import AnalyticsService
from app.modules.audit import AuditLog
from app.modules.billing.service import BillingService
from app.modules.businesses.service import BusinessService
from app.modules.crm.models import LeadCreate, LeadSource, Referral
from app.modules.crm.service import CrmService
from app.modules.identity.models import TenantContext
from app.modules.marketing_api import MarketingProvider
from app.platform.queue import TaskQueue
from app.platform.repository import TenantEntity, TenantRepository, plain
from app.platform.store import DocumentExists, DocumentStore, Filter, Transaction, doc_path
from app.platform.vault import CredentialVault

log = get_logger("campaigns")
TOKEN_NAME = "meta_marketing"  # noqa: S105 - the name of a credential, not its value
_YES = {"yes", "true", "1", "i agree", "agree", "ඔව්", "ஆம்"}


class Ad(TenantEntity):
    """The id is Meta's ad id. Campaign fields stay empty until enrichment succeeds."""

    headline: str | None = None
    name: str | None = None
    adset_id: str | None = None
    adset_name: str | None = None
    campaign_id: str | None = None
    campaign_name: str | None = None
    enriched_at: datetime | None = None


class AdSpend(TenantEntity):
    ad_id: str
    date: str
    amount_minor: int
    currency: str
    is_simulated: bool = False


class MarketingIntegration(TenantEntity):
    page_id: str | None = None
    # The lead-form question that records the customer's agreement to WhatsApp messages.
    opt_in_field: str = "whatsapp_opt_in"
    is_mock: bool = False


class MarketingConnect(BaseModel):
    access_token: str = Field(min_length=10, max_length=1000, repr=False)
    page_id: str | None = Field(None, pattern=r"^\d{5,30}$")
    opt_in_field: str = Field("whatsapp_opt_in", max_length=100)


class CampaignRow(BaseModel):
    """Money is in hundredths of a currency unit. None means the figure is unavailable."""

    campaign_id: str | None
    campaign_name: str
    ad_ids: list[str]
    leads: int
    qualified: int
    converted: int
    revenue_minor: int
    spend_minor: int | None = None
    spend_currency: str | None = None
    cost_per_lead_minor: int | None = None
    cost_per_conversion_minor: int | None = None
    return_on_ad_spend: float | None = None
    is_simulated: bool = False


class CampaignService:
    def __init__(
        self, store: DocumentStore, queue: TaskQueue, vault: CredentialVault, provider: MarketingProvider,
        crm: CrmService, businesses: BusinessService, analytics: AnalyticsService, billing: BillingService,
        audit: AuditLog, clock: Clock,
    ) -> None:
        self._store = store
        self._queue = queue
        self._vault = vault
        self._provider = provider
        self._crm = crm
        self._businesses = businesses
        self._analytics = analytics
        self._billing = billing
        self._audit = audit
        self._now = clock
        self.ads = TenantRepository(store, Ad, "ads")
        self.spend = TenantRepository(store, AdSpend, "ad_spend")
        self.integrations = TenantRepository(store, MarketingIntegration, "integrations")

    # --- Integration ---

    def connect(self, ctx: TenantContext, request: MarketingConnect) -> MarketingIntegration:
        integration = MarketingIntegration(
            id="marketing", business_id=ctx.business_id, page_id=request.page_id,
            opt_in_field=request.opt_in_field, is_mock=self._provider.is_mock, created_at=self._now(),
        )
        if request.page_id:
            self._billing.require_feature(ctx.business_id, "lead_forms")
        previous = self.integration(ctx.business_id)

        def write(tx: Transaction) -> None:
            if request.page_id:
                path = doc_path("page_routes", request.page_id)
                route = tx.get(path)
                if route and route["business_id"] != ctx.business_id:
                    raise Conflict("This page is connected to another business")
                tx.set(path, {"business_id": ctx.business_id})
            if previous and previous.page_id and previous.page_id != request.page_id:
                tx.delete(doc_path("page_routes", previous.page_id))
            tx.set(self.integrations.path(ctx.business_id, "marketing"), plain(integration))

        self._store.run_transaction(write)
        self._vault.put(ctx.business_id, TOKEN_NAME, request.access_token)
        self._audit.record(ctx.business_id, ctx.uid, "marketing.connected", request.page_id)
        for ad in self.ads.all(ctx.business_id, [Filter("enriched_at", "==", None)], maximum=500):
            self._queue.enqueue("ads.enrich", {"business_id": ctx.business_id, "ad_id": ad.id})
        return integration

    def integration(self, business_id: str) -> MarketingIntegration | None:
        return self.integrations.find(business_id, "marketing")

    def disconnect(self, ctx: TenantContext) -> None:
        current = self.integration(ctx.business_id)
        if current and current.page_id:
            self._store.delete(doc_path("page_routes", current.page_id))
        self._vault.delete(ctx.business_id, TOKEN_NAME)
        self.integrations.delete(ctx.business_id, "marketing")
        self._audit.record(ctx.business_id, ctx.uid, "marketing.disconnected")

    def _token(self, business_id: str) -> SecretStr | None:
        token = self._vault.get(business_id, TOKEN_NAME)
        return SecretStr(token) if token else None

    # --- Attribution ---

    def saw_ad(self, business_id: str, referral: Referral) -> None:
        if not referral.ad_id:
            return
        ad = Ad(id=referral.ad_id, business_id=business_id, headline=referral.headline, created_at=self._now())
        try:
            self.ads.create(ad)
        except DocumentExists:
            return
        self._queue.enqueue("ads.enrich", {"business_id": business_id, "ad_id": ad.id})

    def enrich(self, business_id: str, ad_id: str) -> None:
        """Add campaign details if the business connected the Marketing API."""
        token = self._token(business_id)
        if not token:
            return
        info = self._provider.get_ad(token, ad_id)
        self.ads.patch(
            business_id, ad_id, {**info.model_dump(exclude={"ad_id"}), "enriched_at": self._now()}
        )

    def sync_spend(self, business_id: str, days: int = 7) -> None:
        """Refresh recent spend. Meta revises recent days, so each run overwrites them."""
        token = self._token(business_id)
        if not token:
            return
        today = self._businesses.get(business_id).local(self._now()).date()
        for ad in self.ads.all(business_id, maximum=500):
            for day in self._provider.get_spend(token, ad.id, today - timedelta(days=days), today):
                row = AdSpend(
                    id=f"{ad.id}_{day.date}", business_id=business_id, ad_id=ad.id, **day.model_dump(),
                    is_simulated=self._provider.is_mock, updated_at=self._now(),
                )
                self._store.set(self.spend.path(business_id, row.id), plain(row))

    def queue_spend_sync(self) -> None:
        """Queue one task per business that has the Marketing API connected."""
        cursor: str | None = None
        while True:
            page = self._store.query(
                "integration_secrets", [Filter("name", "==", TOKEN_NAME)], limit=300, cursor=cursor
            )
            for row in page.items:
                self._queue.enqueue("ads.sync_spend", {"business_id": row.data["business_id"]})
            cursor = page.next_cursor
            if not cursor:
                return

    # --- Reporting ---

    def report(self, business_id: str, start: date, end: date) -> list[CampaignRow]:
        by_ad = self._analytics.report(business_id, start, end).by_ad
        ads = {ad.id: ad for ad in self.ads.all(business_id)}
        spend: dict[str, list[AdSpend]] = defaultdict(list)
        window = [Filter("date", ">=", start.isoformat()), Filter("date", "<=", end.isoformat())]
        cursor: str | None = None
        while True:
            page = self.spend.list(business_id, window, order_by="date", limit=300, cursor=cursor)
            for row in page.items:
                spend[row.ad_id].append(row)
            cursor = page.next_cursor
            if not cursor:
                break

        groups: dict[str, list[str]] = defaultdict(list)
        for ad_id in sorted(set(by_ad) | set(spend)):
            ad = ads.get(ad_id)
            groups[ad.campaign_id if ad and ad.campaign_id else f"ad:{ad_id}"].append(ad_id)

        currency = self._businesses.get(business_id).currency
        rows = [self._row(key, ids, ads, by_ad, spend, currency) for key, ids in groups.items()]
        return sorted(rows, key=lambda r: r.leads, reverse=True)

    @staticmethod
    def _row(
        key: str, ad_ids: list[str], ads: dict[str, Ad], by_ad: dict[str, dict[str, float]],
        spend: dict[str, list[AdSpend]], currency: str,
    ) -> CampaignRow:
        def total(metric: str) -> int:
            return int(sum(by_ad.get(a, {}).get(metric, 0) for a in ad_ids))

        first = ads.get(ad_ids[0])
        known = not key.startswith("ad:")
        label = first.campaign_name if first and known else None
        fallback = (first.headline if first else None) or f"Ad {ad_ids[0]}"
        row = CampaignRow(
            campaign_id=key if known else None, campaign_name=label or fallback, ad_ids=ad_ids,
            leads=total("leads_new"), qualified=total("leads_qualified"), converted=total("leads_converted"),
            revenue_minor=total("revenue_minor"),
        )
        entries = [s for a in ad_ids for s in spend.get(a, [])]
        currencies = {s.currency for s in entries}
        if len(currencies) == 1:
            row.spend_minor = sum(s.amount_minor for s in entries)
            row.spend_currency = currencies.pop()
            row.is_simulated = any(s.is_simulated for s in entries)
            if row.leads:
                row.cost_per_lead_minor = row.spend_minor // row.leads
            if row.converted:
                row.cost_per_conversion_minor = row.spend_minor // row.converted
            # Return on ad spend is meaningless across currencies.
            if row.spend_minor and row.spend_currency == currency:
                row.return_on_ad_spend = round(row.revenue_minor / row.spend_minor, 2)
        return row

    # --- Facebook Lead Forms ---

    def receive_lead_form(self, page_id: str, payload: dict[str, Any]) -> str | None:
        """Create a lead. WhatsApp contact is allowed only if the form recorded an opt-in."""
        if not page_id.isdigit():
            return None
        route = self._store.get(doc_path("page_routes", page_id))
        if not route:
            return None
        business_id = str(route["business_id"])
        integration, token = self.integration(business_id), self._token(business_id)
        if not integration or not token:
            return None
        answers = self._provider.get_lead_form(token, str(payload["leadgen_id"]))
        opted_in = answers.get(integration.opt_in_field, "").strip().lower() in _YES
        try:
            request = LeadCreate(
                name=answers.get("full_name") or answers.get("first_name") or "Lead form contact",
                phone=answers.get("phone_number", ""), email=answers.get("email") or None,
                whatsapp_opt_in=opted_in,
                opt_in_source=f"Facebook lead form {payload.get('form_id', '')}" if opted_in else None,
            )
            self._crm.create_manual(
                self._businesses.get(business_id), "lead_form", request, source=LeadSource.LEAD_FORM,
                ad_id=str(payload["ad_id"]) if payload.get("ad_id") else None,
            )
        except Conflict:
            return "existing_customer"
        except (ValidationError, InvalidInput):
            log.info("lead_form_invalid", business_id=business_id)
            return "invalid_lead_form"
        return "lead_created"
