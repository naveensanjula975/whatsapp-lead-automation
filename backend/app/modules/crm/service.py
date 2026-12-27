"""Customer and lead use cases."""

import csv
import io
from datetime import datetime
from typing import Any

from app.core.errors import Conflict, InvalidInput, NotFound
from app.core.util import Clock, new_id, normalise_phone, search_term, search_tokens, stable_id
from app.modules.analytics import AnalyticsService
from app.modules.audit import AuditLog
from app.modules.automation.scheduler import FollowupScheduler
from app.modules.businesses.models import Business
from app.modules.businesses.service import BusinessService
from app.modules.crm.models import (
    QUALIFIED_OR_LATER,
    Activity,
    ConsentStatus,
    Customer,
    CustomerUpdate,
    Lead,
    LeadCreate,
    LeadFilters,
    LeadSource,
    LeadStatus,
    LeadUpdate,
    Referral,
)
from app.modules.crm.scoring import Temperature
from app.platform.queue import DomainEvent, EventPublisher, Trigger
from app.platform.repository import ListPage, TenantRepository, plain
from app.platform.store import Data, DocumentStore, Filter, Transaction, doc_path

SYSTEM = "system"
EXPORT_LIMIT = 10_000


def csv_safe(value: Any) -> str:
    """Neutralise values that spreadsheets would run as formulas."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


class CrmService:
    def __init__(
        self, store: DocumentStore, businesses: BusinessService, analytics: AnalyticsService,
        audit: AuditLog, events: EventPublisher, scheduler: FollowupScheduler, clock: Clock,
    ) -> None:
        self._store = store
        self._businesses = businesses
        self._analytics = analytics
        self._audit = audit
        self._events = events
        self._scheduler = scheduler
        self._now = clock
        self.customers = TenantRepository(store, Customer, "customers")
        self.leads = TenantRepository(store, Lead, "leads")
        self.activities = TenantRepository(store, Activity, "activities")

    # --- Inbound contact resolution ---

    def _ref_path(self, business_id: str, kind: str, value: str) -> str:
        return f"{doc_path('businesses', business_id)}/contact_refs/{stable_id(kind, value)}"

    def _refs(self, business_id: str, wa_id: str | None, wa_user_id: str | None) -> list[str]:
        refs = []
        if wa_user_id:
            refs.append(self._ref_path(business_id, "wa_user_id", wa_user_id))
        if wa_id:
            refs.append(self._ref_path(business_id, "phone", wa_id))
        return refs

    def resolve_inbound(
        self, business_id: str, *, wa_id: str | None, wa_user_id: str | None, name: str, at: datetime,
        is_synthetic: bool = False,
    ) -> Customer:
        """Find or create the customer behind a message. Safe to run twice."""
        refs = self._refs(business_id, wa_id, wa_user_id)
        if not refs:
            raise InvalidInput("The message has no sender identity")
        new_customer_id = new_id()

        def resolve(tx: Transaction) -> Customer:
            found = [tx.get(ref) for ref in refs]
            customer_id = next((r["customer_id"] for r in found if r), None)
            data = tx.get(self.customers.path(business_id, customer_id)) if customer_id else None
            if data:
                customer = Customer.model_validate(data)
            else:
                customer = Customer(
                    id=new_customer_id, business_id=business_id, created_at=at, is_synthetic=is_synthetic
                )
            customer.name = customer.name or name
            customer.wa_id = wa_id or customer.wa_id
            customer.wa_user_id = wa_user_id or customer.wa_user_id
            customer.phone = customer.phone or wa_id
            customer.last_inbound_at = max(customer.last_inbound_at or at, at)
            customer.updated_at = self._now()
            if customer.consent == ConsentStatus.UNKNOWN:
                customer.consent = ConsentStatus.INBOUND
                customer.consent_source = "Customer sent a WhatsApp message"
                customer.consent_at = at
            customer.search_tokens = search_tokens(customer.name, customer.phone, customer.email)
            tx.set(self.customers.path(business_id, customer.id), plain(customer))
            for ref, existing in zip(refs, found, strict=True):
                if not existing:
                    tx.set(ref, {"business_id": business_id, "customer_id": customer.id})
            return customer

        return self._store.run_transaction(resolve)

    def ensure_lead(
        self, business: Business, customer: Customer, *, origin_key: str, referral: Referral | None,
        conversation_id: str, at: datetime,
    ) -> tuple[Lead, bool]:
        """Attach the message to the open lead, or open a new one.

        A new lead opens on first contact, after a lost lead, or when a past buyer returns
        through an ad. Returns whether this origin created the lead, including on retries.
        """
        lead_id = stable_id("lead", business.id, origin_key)
        customer_path = self.customers.path(business.id, customer.id)

        def ensure(tx: Transaction) -> Lead:
            current = tx.get(customer_path) or {}
            active_id = current.get("active_lead_id")
            data = tx.get(self.leads.path(business.id, active_id)) if active_id else None
            lead = Lead.model_validate(data) if data else None
            reopen = lead is not None and (
                lead.status == LeadStatus.LOST or (lead.status == LeadStatus.CONVERTED and referral)
            )
            if lead and (not reopen or lead.id == lead_id):
                tx.update(
                    self.leads.path(business.id, lead.id),
                    {
                        "last_interaction_at": max(lead.last_interaction_at, at),
                        "conversation_id": conversation_id,
                        "updated_at": self._now(),
                    },
                )
                return lead
            score = business.scoring.initial(from_ad=referral is not None)
            lead = Lead(
                id=lead_id, business_id=business.id, customer_id=customer.id, name=customer.name,
                phone=customer.phone, email=customer.email,
                source=LeadSource.WHATSAPP_AD if referral else LeadSource.WHATSAPP_ORGANIC,
                referral=referral, ad_id=referral.ad_id if referral else None,
                score=score, temperature=business.scoring.temperature(score),
                conversation_id=conversation_id, currency=business.currency, last_interaction_at=at,
                created_at=at, origin_key=origin_key, search_tokens=customer.search_tokens,
                is_synthetic=customer.is_synthetic,
            )
            tx.set(self.leads.path(business.id, lead.id), plain(lead))
            tx.update(customer_path, {"active_lead_id": lead.id})
            return lead

        lead = self._store.run_transaction(ensure)
        created = lead.origin_key == origin_key
        if created:
            self._lead_created(lead, SYSTEM)
        return lead, created

    def _lead_created(self, lead: Lead, actor: str) -> None:
        self._analytics.record(
            lead.business_id, f"lead-new:{lead.id}", {"leads_new": 1}, at=lead.created_at,
            source=lead.source.value, ad_id=lead.ad_id,
        )
        self._log(lead, "created", f"Lead created from {lead.source.value.replace('_', ' ')}", actor,
                  key=f"created:{lead.id}")

    # --- Lead changes ---

    def create_manual(
        self, business: Business, uid: str, request: LeadCreate, *, source: LeadSource = LeadSource.MANUAL,
        ad_id: str | None = None,
    ) -> Lead:
        phone = normalise_phone(request.phone)
        if not 7 <= len(phone) <= 15:
            raise InvalidInput("Enter the phone number with its country code")
        now = self._now()
        ref = self._ref_path(business.id, "phone", phone)
        customer = Customer(
            business_id=business.id, name=request.name, phone=phone, wa_id=phone, email=request.email,
            tags=request.tags, search_tokens=search_tokens(request.name, phone, request.email),
            consent=ConsentStatus.OPTED_IN if request.whatsapp_opt_in else ConsentStatus.UNKNOWN,
            consent_source=request.opt_in_source, consent_at=now if request.whatsapp_opt_in else None,
            created_at=now,
        )
        score = business.scoring.initial(from_ad=False)
        lead = Lead(
            business_id=business.id, customer_id=customer.id, name=request.name, phone=phone,
            email=request.email, source=source, ad_id=ad_id, tags=request.tags, score=score,
            temperature=business.scoring.temperature(score), currency=business.currency,
            estimated_value_minor=request.estimated_value_minor, last_interaction_at=now,
            search_tokens=customer.search_tokens, created_at=now,
        )
        customer.active_lead_id = lead.id

        def write(tx: Transaction) -> None:
            existing = tx.get(ref)
            if existing:
                raise Conflict(
                    "A customer with this phone number already exists",
                    code="duplicate_customer", details={"customer_id": existing["customer_id"]},
                )
            tx.set(ref, {"business_id": business.id, "customer_id": customer.id})
            tx.create(self.customers.path(business.id, customer.id), plain(customer))
            tx.create(self.leads.path(business.id, lead.id), plain(lead))

        self._store.run_transaction(write)
        self._lead_created(lead, uid)
        return lead

    def update_lead(self, business_id: str, lead_id: str, uid: str, request: LeadUpdate) -> Lead:
        lead = self.leads.get(business_id, lead_id)
        changes: Data = request.model_dump(exclude_unset=True)
        status = changes.pop("status", None)
        for required in ("name", "tags", "interested_products"):
            if changes.get(required, "") is None:
                del changes[required]
        if "name" in changes or "email" in changes:
            changes["search_tokens"] = search_tokens(
                changes.get("name", lead.name), lead.phone, changes.get("email", lead.email)
            )
        if changes:
            self.leads.patch(business_id, lead_id, changes)
        if "assigned_to" in changes and changes["assigned_to"] != lead.assigned_to:
            self._log(lead, "assigned", "Lead assigned" if changes["assigned_to"] else "Lead unassigned", uid,
                      data={"assigned_to": changes["assigned_to"]})
        if status and status != lead.status:
            self.change_status(business_id, lead_id, LeadStatus(status), uid)
        return self.leads.get(business_id, lead_id)

    def change_status(
        self, business_id: str, lead_id: str, status: LeadStatus, actor: str, *, depth: int = 0
    ) -> None:
        lead = self.leads.get(business_id, lead_id)
        if lead.status == status:
            return
        changes: Data = {"status": status}
        if status == LeadStatus.CONVERTED:
            changes["converted_at"] = self._now()
        self.leads.patch(business_id, lead_id, changes)
        self._log(lead, "status", f"Status changed from {lead.status.value} to {status.value}", actor)
        dimensions: dict[str, Any] = {
            "source": lead.source.value, "ad_id": lead.ad_id, "agent": lead.assigned_to,
        }
        if status in QUALIFIED_OR_LATER:
            self._analytics.record(
                business_id, f"lead-qualified:{lead_id}", {"leads_qualified": 1}, **dimensions
            )
        if status == LeadStatus.CONVERTED:
            self._analytics.record(
                business_id, f"lead-converted:{lead_id}", {"leads_converted": 1}, **dimensions
            )
        if status in (LeadStatus.CONVERTED, LeadStatus.LOST) and lead.conversation_id:
            self._scheduler.cancel_for_conversation(business_id, lead.conversation_id, f"lead_{status.value}")
        self._events.publish(
            DomainEvent(
                type=Trigger.LEAD_STATUS_CHANGED, business_id=business_id, lead_id=lead_id,
                customer_id=lead.customer_id, conversation_id=lead.conversation_id,
                data={"from": lead.status.value, "to": status.value}, depth=depth,
            )
        )

    def mark_contacted(self, business_id: str, lead_id: str) -> None:
        if self.leads.get(business_id, lead_id).status == LeadStatus.NEW:
            self.change_status(business_id, lead_id, LeadStatus.CONTACTED, SYSTEM)

    def apply_intent(
        self, business: Business, lead_id: str, *, intent: str, ai_score: int | None,
        product_ids: list[str], details: dict[str, str], language: str | None,
    ) -> Lead:
        """Update score and temperature by rule. AI-extracted details are stored as suggestions only."""
        lead = self.leads.get(business.id, lead_id)
        score = business.scoring.updated(lead.score, intent, ai_score)
        temperature = business.scoring.temperature(score)
        self.leads.patch(
            business.id,
            lead_id,
            {
                "score": score,
                "temperature": temperature,
                "last_intent": intent,
                "interested_products": list(dict.fromkeys([*lead.interested_products, *product_ids]))[:20],
                "suggested_details": {**lead.suggested_details, **details},
            },
        )
        if language:
            self.customers.patch(business.id, lead.customer_id, {"language": language})
        if temperature == Temperature.HOT:
            self._analytics.record(
                business.id, f"lead-hot:{lead_id}", {"leads_hot": 1},
                source=lead.source.value, ad_id=lead.ad_id,
            )
            if lead.status in (LeadStatus.NEW, LeadStatus.CONTACTED):
                self.change_status(business.id, lead_id, LeadStatus.QUALIFIED, SYSTEM)
        return self.leads.get(business.id, lead_id)

    def add_tag(self, business_id: str, lead_id: str, tag: str) -> None:
        lead = self.leads.get(business_id, lead_id)
        if tag not in lead.tags and len(lead.tags) < 20:
            self.leads.patch(business_id, lead_id, {"tags": [*lead.tags, tag]})

    def add_note(self, business_id: str, lead_id: str, uid: str, text: str) -> Activity:
        return self._log(self.leads.get(business_id, lead_id), "note", text, uid)

    def log(self, business_id: str, lead_id: str, kind: Any, text: str, actor: str, key: str | None = None) -> None:
        self._log(self.leads.get(business_id, lead_id), kind, text, actor, key=key)

    def _log(
        self, lead: Lead, kind: Any, text: str, actor: str, *, key: str | None = None, data: Data | None = None
    ) -> Activity:
        now = self._now()
        entry = Activity(
            id=stable_id("activity", key) if key else new_id(),
            business_id=lead.business_id, lead_id=lead.id, customer_id=lead.customer_id, kind=kind,
            text=text, actor=actor, data=data or {}, created_at=now, updated_at=now,
        )
        self._store.set(self.activities.path(lead.business_id, entry.id), plain(entry))
        return entry

    # --- Queries ---

    def list_leads(
        self, business_id: str, filters: LeadFilters, *, limit: int, cursor: str | None
    ) -> ListPage[Lead]:
        if filters.tag and filters.search:
            raise InvalidInput("Search and tag filters cannot be combined")
        conditions = [
            Filter(field, "==", plain(value))
            for field in ("status", "temperature", "source", "assigned_to")
            if (value := getattr(filters, field)) is not None
        ]
        if filters.tag:
            conditions.append(Filter("tags", "array_contains", filters.tag))
        if filters.search:
            term = search_term(filters.search)
            if not term:
                return ListPage(items=[])
            conditions.append(Filter("search_tokens", "array_contains", term))
        return self.leads.list(
            business_id, conditions, order_by=filters.sort, limit=limit, cursor=cursor
        )

    def list_customers(
        self, business_id: str, *, search: str | None, limit: int, cursor: str | None
    ) -> ListPage[Customer]:
        conditions = []
        if search:
            term = search_term(search)
            if not term:
                return ListPage(items=[])
            conditions.append(Filter("search_tokens", "array_contains", term))
        return self.customers.list(business_id, conditions, limit=limit, cursor=cursor)

    def timeline(self, business_id: str, lead_id: str, cursor: str | None) -> ListPage[Activity]:
        self.leads.get(business_id, lead_id)
        return self.activities.list(business_id, [Filter("lead_id", "==", lead_id)], cursor=cursor)

    def export_leads(self, business_id: str, uid: str) -> str:
        output = io.StringIO()
        writer = csv.writer(output)
        columns = [
            "id", "name", "phone", "email", "source", "status", "temperature", "score", "tags",
            "estimated_value_minor", "currency", "created_at", "last_interaction_at",
        ]
        writer.writerow(columns)
        rows = self.leads.all(business_id, maximum=EXPORT_LIMIT)
        for lead in rows:
            record = plain(lead)
            record["tags"] = "; ".join(lead.tags)
            writer.writerow([csv_safe(record[c]) for c in columns])
        self._audit.record(business_id, uid, "leads.exported", None, {"count": len(rows)})
        return output.getvalue()

    # --- Customers, consent and privacy ---

    def update_customer(self, business_id: str, customer_id: str, request: CustomerUpdate) -> Customer:
        customer = self.customers.get(business_id, customer_id)
        changes = {k: v for k, v in request.model_dump(exclude_unset=True).items() if v is not None or k == "email"}
        merged = customer.model_copy(update=changes)
        self.customers.patch(
            business_id, customer_id,
            {**changes, "search_tokens": search_tokens(merged.name, merged.phone, merged.email)},
        )
        return self.customers.get(business_id, customer_id)

    def set_consent(
        self, business_id: str, customer_id: str, status: ConsentStatus, source: str, actor: str
    ) -> Customer:
        customer = self.customers.get(business_id, customer_id)
        self.customers.patch(
            business_id, customer_id,
            {"consent": status, "consent_source": source, "consent_at": self._now()},
        )
        if status == ConsentStatus.OPTED_OUT:
            self._scheduler.cancel_for_customer(business_id, customer_id, "opted_out")
        if customer.active_lead_id:
            self.log(business_id, customer.active_lead_id, "consent", f"Consent: {status.value}", actor)
        self._audit.record(business_id, actor, "customer.consent", customer_id, {"status": status})
        return self.customers.get(business_id, customer_id)

    def referenced_by_phone(self, business_id: str, phone: str) -> Customer | None:
        ref = self._store.get(self._ref_path(business_id, "phone", normalise_phone(phone)))
        return self.customers.find(business_id, ref["customer_id"]) if ref else None

    def forget_customer(self, business_id: str, customer_id: str) -> Customer:
        """Delete the customer, their leads, activities and contact references."""
        customer = self.customers.find(business_id, customer_id)
        if not customer:
            raise NotFound("Customer not found")
        for repo in (self.activities, self.leads):
            for row in repo.all(business_id, [Filter("customer_id", "==", customer_id)], maximum=100_000):
                repo.delete(business_id, row.id)
        for ref in self._refs(business_id, customer.phone, customer.wa_user_id):
            self._store.delete(ref)
        self.customers.delete(business_id, customer_id)
        return customer
