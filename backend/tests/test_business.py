"""The full customer journey, plus CRM, orders, campaigns, analytics, billing and privacy."""

from datetime import timedelta

import pytest

from app.core.errors import Conflict, InvalidInput, PlanLimitReached
from app.modules.campaigns import MarketingConnect
from app.modules.catalog import (
    CartItem,
    DeliveryDetails,
    OrderCreate,
    OrderStatus,
    OrderUpdate,
    PaymentStatus,
)
from app.modules.crm.models import ConsentStatus, LeadCreate, LeadFilters, LeadSource, LeadStatus, LeadUpdate
from app.modules.crm.service import csv_safe
from app.modules.identity.models import Role
from app.modules.messaging.models import MessageStatus, Mode
from app.platform.memory_store import MemoryStore
from app.platform.store import Filter, Increment
from app.worker.handlers import run_task
from scripts.payloads import ad_referral, envelope, status_update
from tests.conftest import CUSTOMER, NUMBER

AD = "120000000000001"
API = "/api/v1/businesses"


def test_journey_from_advertisement_to_human_takeover(world, client, as_user):
    business, ctx = world.business()
    world.product(ctx)
    url = f"{API}/{business.id}"
    headers = as_user("owner")

    # A customer who clicked an ad sends a message.
    world.receive("Hi, how much is the linen shirt?", referral=ad_referral(AD))
    lead = client.get(f"{url}/leads", headers=headers).json()["items"][0]
    assert lead["source"] == "whatsapp_ad"
    assert lead["referral"]["ad_id"] == AD
    assert lead["referral"]["ctwa_clid"]
    assert lead["score"] > 30

    # The AI answered from the catalogue, and delivery was tracked.
    conversation = client.get(f"{url}/conversations", headers=headers).json()["items"][0]
    base = f"{url}/conversations/{conversation['id']}"
    messages = client.get(f"{base}/messages", headers=headers).json()["items"]
    question, reply = sorted(messages, key=lambda m: m["direction"])
    assert (question["direction"], reply["sender"]) == ("in", "ai")
    assert "LKR 4,990.00" in reply["text"]
    assert reply["status"] == "read"

    # A person takes over, so the AI stays quiet.
    taken = client.patch(base, json={"mode": "human"}, headers=headers).json()
    assert (taken["mode"], taken["assigned_to"]) == ("human", "owner")
    world.advance(minutes=5)
    world.receive("Can you gift wrap it?")
    assert len(world.whatsapp.sent) == 1

    # The agent answers. Sending twice with the same key sends once.
    body = {"content": {"kind": "text", "text": "Of course!"}, "idempotency_key": "click-0001"}
    for _ in range(2):
        assert client.post(f"{base}/messages", json=body, headers=headers).status_code == 202
    world.drain()
    assert len(world.whatsapp.sent) == 2

    # Automation resumes only when asked.
    client.patch(base, json={"mode": "ai"}, headers=headers)
    world.advance(minutes=1)
    world.receive("Hello?")
    assert len(world.whatsapp.sent) == 3

    totals = world.totals(business.id)
    assert (totals["leads_new"], totals["messages_in"]) == (1, 3)
    assert (totals["messages_automated"], totals["messages_human"]) == (2, 1)
    assert totals["responses"] == 3


def test_message_outside_the_window_is_refused_by_the_api(world, client, as_user):
    business, _ = world.business()
    world.receive("Hello")
    conversation = world.conversation(business.id)
    world.advance(hours=25)
    body = {"content": {"kind": "text", "text": "Hi"}, "idempotency_key": "late-00001"}
    response = client.post(
        f"{API}/{business.id}/conversations/{conversation.id}/messages", json=body, headers=as_user("owner")
    )
    assert response.status_code == 409
    assert response.json()["error"]["details"]["reason"] == "messaging_window_closed"


def test_consent_withdrawn_after_queueing_stops_the_send(world):
    business, _ = world.business()
    world.receive("Hello")
    world.advance(minutes=1)
    world.receive("Another", drain=False)
    customer = world.c.crm.customers.list(business.id).items[0]
    world.c.crm.set_consent(business.id, customer.id, ConsentStatus.OPTED_OUT, "Called the shop", "owner")
    world.drain()
    assert len(world.whatsapp.sent) == 1


def test_partial_settings_update_keeps_the_other_settings(world):
    _, ctx = world.business()
    world.update(ctx, ai={"instructions": "Be brief", "confidence_threshold": 0.8})
    updated = world.update(ctx, ai={"enabled": False})
    assert (updated.ai.enabled, updated.ai.instructions, updated.ai.confidence_threshold) == (False, "Be brief", 0.8)


# --- CRM ---


def test_returning_buyer_from_an_ad_opens_a_new_lead(world):
    business, _ = world.business()
    world.receive("Hello")
    first = world.c.crm.leads.list(business.id).items[0]
    world.c.crm.update_lead(business.id, first.id, "owner", LeadUpdate(status=LeadStatus.CONVERTED))
    world.advance(days=1)
    world.receive("Where is my order?")
    assert world.c.crm.leads.count(business.id) == 1
    world.advance(days=1)
    world.receive("I saw your new ad", referral=ad_referral(AD))
    assert world.c.crm.leads.count(business.id) == 2


def test_manual_lead_duplicates_and_consent(world):
    business, _ = world.business()
    lead = world.c.crm.create_manual(business, "owner", LeadCreate(name="Nuwan", phone="+94 77 123 4567"))
    customer = world.c.crm.customers.get(business.id, lead.customer_id)
    assert customer.consent == ConsentStatus.UNKNOWN
    with pytest.raises(Conflict):
        world.c.crm.create_manual(business, "owner", LeadCreate(name="Copy", phone="0094771234567"))
    # The same person writes on WhatsApp and is matched by phone number.
    world.receive("Hello", sender=CUSTOMER)
    assert world.c.crm.leads.count(business.id) == 1


def test_lead_filters_search_and_pagination(world):
    business, _ = world.business()
    for index in range(5):
        world.advance(minutes=1)
        request = LeadCreate(name=f"Person{index} Silva", phone=f"9477000000{index}")
        world.c.crm.create_manual(business, "owner", request)

    def find(limit=50, cursor=None, **filters):
        return world.c.crm.list_leads(business.id, LeadFilters(**filters), limit=limit, cursor=cursor)

    assert [x.name for x in find(search="person3").items] == ["Person3 Silva"]
    assert len(find(search="silva", status=LeadStatus.NEW).items) == 5
    assert find(status=LeadStatus.LOST).items == []
    names, cursor = [], None
    while True:
        page = find(limit=2, cursor=cursor)
        names += [x.name for x in page.items]
        cursor = page.next_cursor
        if not cursor:
            break
    assert names == [f"Person{i} Silva" for i in (4, 3, 2, 1, 0)]
    with pytest.raises(InvalidInput):
        find(cursor="%%%")


def test_csv_export_neutralises_formulas():
    assert csv_safe("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert csv_safe("Amaya") == "Amaya"


# --- Orders ---


def order_for(world, ctx, product, quantity=2):
    customer = world.c.crm.customers.list(ctx.business_id).items[0]
    return world.c.catalog.create_order(
        ctx,
        OrderCreate(
            customer_id=customer.id, delivery_fee_minor=40000,
            items=[CartItem(product_id=product.id, variant_id="m-white", quantity=quantity)],
            delivery=DeliveryDetails(recipient="Amaya", phone=CUSTOMER, address="1 Test Road"),
        ),
    )


def stock(world, ctx, product):
    return world.c.catalog.products.get(ctx.business_id, product.id).variants[0].stock


def test_order_prices_stock_and_revenue(world):
    business, ctx = world.business()
    product = world.product(ctx, discount_percent=10)
    world.receive("Hello", referral=ad_referral(AD))
    order = order_for(world, ctx, product)
    assert order.total_minor == 2 * 449100 + 40000
    assert stock(world, ctx, product) == 5
    for _ in range(2):  # Confirming twice has no further effect.
        world.c.catalog.update_order(ctx, order.id, OrderUpdate(status=OrderStatus.CONFIRMED))
    assert stock(world, ctx, product) == 3
    assert world.totals(business.id)["revenue_minor"] == order.total_minor
    assert world.c.crm.leads.list(business.id).items[0].status == LeadStatus.CONVERTED
    world.c.catalog.update_order(ctx, order.id, OrderUpdate(status=OrderStatus.CANCELLED))
    assert stock(world, ctx, product) == 5
    assert world.totals(business.id)["revenue_minor"] == 0


def test_order_rules(world):
    _, ctx = world.business()
    product = world.product(ctx)
    world.receive("Hello")
    too_many = order_for(world, ctx, product, quantity=6)
    with pytest.raises(Conflict, match="Not enough stock"):
        world.c.catalog.update_order(ctx, too_many.id, OrderUpdate(status=OrderStatus.CONFIRMED))
    assert stock(world, ctx, product) == 5
    with pytest.raises(Conflict):
        world.c.catalog.update_order(ctx, too_many.id, OrderUpdate(status=OrderStatus.DELIVERED))
    with pytest.raises(Conflict):
        world.c.catalog.update_order(ctx, too_many.id, OrderUpdate(payment_status=PaymentStatus.REFUNDED))


# --- Campaigns ---


def test_unavailable_ad_figures_stay_empty(world):
    business, _ = world.business()
    world.receive("Hello", referral=ad_referral(AD, "Sale"))
    day = world.now.date()
    row = world.c.campaigns.report(business.id, day, day)[0]
    assert (row.leads, row.campaign_id, row.campaign_name) == (1, None, "Sale")
    assert (row.spend_minor, row.cost_per_lead_minor, row.return_on_ad_spend) == (None, None, None)


def test_enriched_campaign_report(world):
    business, ctx = world.business()
    world.receive("Hello", referral=ad_referral(AD))
    world.c.campaigns.connect(ctx, MarketingConnect(access_token="marketing-token"))
    world.drain()
    world.c.campaigns.sync_spend(business.id)
    day = world.now.date()
    row = world.c.campaigns.report(business.id, day, day)[0]
    assert row.campaign_name.startswith("Simulated campaign")
    assert row.cost_per_lead_minor == row.spend_minor
    assert row.cost_per_conversion_minor is None
    assert row.is_simulated


def test_lead_form_contact_needs_recorded_opt_in(world, monkeypatch):
    business, ctx = world.business()
    world.c.billing.update_subscription(business.id, feature_flags={"lead_forms": True})
    world.c.campaigns.connect(ctx, MarketingConnect(access_token="marketing-token", page_id="300000000000001"))

    def submit(leadgen_id, opt_in):
        answers = {"full_name": "Form Lead", "phone_number": f"+9470{leadgen_id}", "whatsapp_opt_in": opt_in}
        monkeypatch.setattr(world.c.adapters.marketing, "get_lead_form", lambda *_: answers)
        form = {"page_id": "300000000000001", "leadgen_id": leadgen_id, "form_id": "1"}
        world.deliver(envelope(form, field="leadgen"))
        customer = world.c.crm.referenced_by_phone(business.id, f"9470{leadgen_id}")
        assert customer is not None
        return customer.consent

    assert submit("1234567", "yes") == ConsentStatus.OPTED_IN
    assert submit("7654321", "") == ConsentStatus.UNKNOWN
    assert {x.source for x in world.c.crm.leads.list(business.id).items} == {LeadSource.LEAD_FORM}
    assert world.whatsapp.sent == []


# --- Analytics ---


def test_analytics_counts_each_fact_once_in_local_time(world):
    business, _ = world.business()
    late = world.now.replace(hour=19)  # Already the next day in Colombo.
    for _ in range(3):
        world.c.analytics.record(business.id, "fact-1", {"leads_new": 1}, at=late)
    report = world.c.analytics.report(business.id, world.now.date(), world.now.date() + timedelta(days=1))
    assert report.totals["leads_new"] == 1
    assert [d.counters.get("leads_new", 0) for d in report.days] == [0, 1]
    assert report.average_response_seconds is None
    assert report.estimated_ai_cost_usd is None


# --- Billing ---


def test_plan_limits(world):
    business, ctx = world.business()
    world.c.billing.update_subscription(business.id, limit_overrides={"monthly_messages": 1})
    world.receive("Hello")
    world.advance(minutes=1)
    world.receive("Hello again")
    assert len(world.whatsapp.sent) == 1
    assert world.conversation(business.id).mode == Mode.HUMAN
    with pytest.raises(PlanLimitReached):
        world.c.billing.require_feature(business.id, "lead_forms")


def test_expired_trial_stops_automation(world):
    business, _ = world.business()
    world.advance(days=15)
    world.receive("Hello")
    assert world.whatsapp.sent == []
    assert world.conversation(business.id).needs_human


# --- Privacy ---


def test_customer_export_and_erasure(world, client, as_user):
    business, ctx = world.business()
    product = world.product(ctx)
    world.receive("My name is Amaya", referral=ad_referral(AD))
    order_for(world, ctx, product)
    customer = world.c.crm.customers.list(business.id).items[0]
    world.c.automations.add_appointment(
        ctx, customer.active_lead_id, "Fitting for Amaya", world.now + timedelta(days=2)
    )
    url = f"{API}/{business.id}/customers/{customer.id}"
    exported = client.get(f"{url}/export", headers=as_user("owner")).json()
    assert exported["messages"]
    assert exported["orders"]
    assert exported["appointments"]

    assert client.delete(url, headers=as_user("owner")).status_code == 204
    remaining = str({p: d for p, d in world.store._docs.items() if not p.startswith("webhook_events/")})
    assert CUSTOMER not in remaining
    assert "Amaya" not in remaining
    assert world.c.catalog.orders.count(business.id) == 1  # Kept for accounting, without personal data.
    world.receive("Hello")
    assert world.c.crm.customers.list(business.id).items[0].id != customer.id


def run_retention(world):
    run_task(world.c, "privacy.queue_retention", {})
    world.drain()


def test_inactive_customers_are_deleted_after_the_chosen_period(world):
    business, ctx = world.business()
    product = world.product(ctx)
    world.update(ctx, privacy={"delete_inactive_after_days": 90})
    world.c.crm.create_manual(business, "owner", LeadCreate(name="Walk-in", phone="94770000003"))
    for index, sender in enumerate(("94770000001", "94770000002", "94770000004")):
        world.advance(minutes=1)
        world.receive(f"Hello {index}", sender=sender)
    order = order_for(world, ctx, product)  # For the newest customer, 94770000004.

    def phones():
        return {c.phone[-1] for c in world.c.crm.customers.list(business.id).items}

    world.advance(days=60)
    world.receive("Still there?", sender="94770000002")
    run_retention(world)
    assert phones() == {"1", "2", "3", "4"}

    world.advance(days=31)
    run_retention(world)
    assert phones() == {"2", "4"}, "recent contact and unfinished orders keep a customer"
    remaining = str({p: d for p, d in world.store._docs.items() if not p.startswith("webhook_events/")})
    assert "94770000001" not in remaining
    assert "Walk-in" not in remaining
    deleted = [e for e in world.c.audit.entries.list(business.id, limit=100).items if e.action == "customer.deleted"]
    assert [e.actor for e in deleted] == ["system", "system"]

    world.c.catalog.update_order(ctx, order.id, OrderUpdate(status=OrderStatus.CANCELLED))
    world.advance(days=91)
    run_retention(world)
    assert phones() == set()
    assert world.c.catalog.orders.count(business.id) == 1


def test_customers_are_kept_without_a_retention_period(world):
    business, ctx = world.business()
    world.update(ctx, privacy={"delete_inactive_after_days": 90})
    world.receive("Hello")
    customer = world.c.crm.customers.list(business.id).items[0]
    world.advance(days=100)
    # Turned off after the customer's task was queued, so the task must do nothing.
    assert world.c.privacy.expire(business.id) == 1
    world.update(ctx, privacy={"delete_inactive_after_days": None})
    world.drain()
    run_retention(world)
    assert world.c.crm.customers.find(business.id, customer.id)


def test_a_retention_period_needs_permission_to_delete_customers(world, client, as_user):
    business, _ = world.business()
    world.member(business.id, "mia", Role.MANAGER)

    def save(uid, **changes):
        return client.patch(f"{API}/{business.id}", json=changes, headers=as_user(uid))

    period = {"delete_inactive_after_days": 365}
    assert save("mia", description="Clothes").status_code == 200
    assert save("mia", privacy=period).status_code == 403
    assert save("owner", privacy=period).json()["privacy"] == period
    assert save("owner", privacy={"delete_inactive_after_days": 30}).status_code == 422
    assert save("owner", privacy={"delete_inactive_after_days": None}).json()["privacy"] == {
        "delete_inactive_after_days": None
    }


# --- Store semantics the app depends on ---


def test_failed_transaction_leaves_no_trace():
    store = MemoryStore()
    store.set("a/1", {"n": 1})

    def broken(tx):
        tx.update("a/1", {"n": Increment(5)})
        tx.create("a/1", {"n": 9})

    with pytest.raises(Exception, match="a/1"):
        store.run_transaction(broken)
    assert store.get("a/1") == {"n": 1}

    def read_after_write(tx):
        tx.set("a/2", {})
        tx.get("a/1")

    with pytest.raises(RuntimeError):
        store.run_transaction(read_after_write)


def test_queries_do_not_return_nested_collections():
    store = MemoryStore()
    store.set("a/1", {"x": 1})
    store.set("a/1/b/2", {"x": 1})
    assert [d.id for d in store.query("a", [Filter("x", "==", 1)]).items] == ["1"]


def test_failed_status_is_recorded(world):
    business, _ = world.business()
    world.receive("Hello", drain=False)
    # Run everything except the simulated delivery statuses.
    while world.queue.items:
        name, payload = world.queue.items.popleft()
        if name != "simulate.statuses":
            run_task(world.c, name, payload)
    message = world.outgoing(business.id)[0]
    world.deliver(
        status_update(message.wa_message_id, "failed", phone_number_id=NUMBER, at=world.now, error_code=131026)
    )
    failed = world.outgoing(business.id)[0]
    assert (failed.status, failed.error_code) == (MessageStatus.FAILED, "whatsapp_131026")
