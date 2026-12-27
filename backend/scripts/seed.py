"""Fill the local emulators with a labelled demonstration clothing business.

    python -m scripts.seed

All people, messages and orders are synthetic. The script goes through the real services, so
the dashboard figures come from stored events like any other business's.
"""

import json
import os
from dataclasses import replace
from datetime import UTC, datetime, timedelta

from firebase_admin import auth

from app.config import get_settings
from app.container import Container, build_container
from app.modules.automation.models import AutomationInput
from app.modules.businesses.models import AISettings, BusinessCreate, BusinessUpdate, ContactDetails, OpeningInterval
from app.modules.campaigns import MarketingConnect
from app.modules.catalog import CartItem, DeliveryDetails, OrderCreate, OrderStatus, OrderUpdate, ProductInput
from app.modules.identity.models import Membership, Principal, Role, TenantContext
from app.modules.identity.service import membership_path
from app.modules.knowledge.service import TextKnowledge
from app.modules.messaging.models import MessageTemplate, NumberConnect, TemplateStatus
from app.modules.messaging.webhooks import sign
from app.platform.cache import MemoryCache
from app.platform.queue import MemoryQueue
from app.platform.repository import plain
from app.worker.handlers import run_task
from scripts.payloads import ad_referral, text_message

PHONE_NUMBER_ID = "100000000000001"
WABA_ID = "200000000000001"
PASSWORD = "demo-password"  # noqa: S105 - emulator accounts only
SIMULATED_TOKEN = "simulated-access-token"  # noqa: S105 - never sent anywhere
ACCOUNTS = [
    ("owner@demo.example", "Demo Owner", Role.OWNER),
    ("manager@demo.example", "Demo Manager", Role.MANAGER),
    ("sales@demo.example", "Demo Sales Agent", Role.SALES_AGENT),
    ("support@demo.example", "Demo Support Agent", Role.SUPPORT_AGENT),
]
ADMIN = "admin@demo.example"

PRODUCTS = [
    ("Linen Shirt", "Breathable linen shirt for warm weather.", "Shirts", 499000, 0, ["White", "Sky Blue"]),
    ("Batik Dress", "Hand-made batik dress with side pockets.", "Dresses", 899000, 10, ["Indigo", "Maroon"]),
    ("Cotton Saree", "Handloom cotton saree with a contrast border.", "Sarees", 1250000, 0, ["Green", "Red"]),
    ("Slim Denim", "Stretch denim jeans with a slim fit.", "Trousers", 650000, 0, ["Dark Blue"]),
]

# (days ago, sender, name, ad id, messages)
CONVERSATIONS: list[tuple[float, str, str, str | None, list[str]]] = [
    (6, "94700000001", "Nimali (synthetic)", "120000000000001",
     ["Hi", "How much is the linen shirt?", "I want to buy the linen shirt in white"]),
    (5, "94700000002", "Kasun (synthetic)", "120000000000002", ["මේ batik dress එක කීයද?"]),
    (4, "94700000003", "Priya (synthetic)", "120000000000001", ["வணக்கம், saree விலை என்ன?"]),
    (3, "94700000004", "Dilan (synthetic)", None, ["Do you deliver to Kandy?"]),
    (2, "94700000005", "Fathima (synthetic)", "120000000000003", ["My order arrived damaged"]),
    (0.1, "94700000006", "Ruwan (synthetic)", "120000000000002", ["Is the denim available in size L?"]),
]


def ensure_user(email: str, name: str, claims: dict[str, bool] | None = None) -> str:
    try:
        user = auth.get_user_by_email(email)
    except auth.UserNotFoundError:
        user = auth.create_user(email=email, password=PASSWORD, display_name=name, email_verified=True)
    if claims:
        auth.set_custom_user_claims(user.uid, claims)
    return str(user.uid)


def automation(name: str, trigger: dict[str, object], actions: list[dict[str, object]]) -> AutomationInput:
    """A straight-line workflow: one trigger followed by actions."""
    nodes: list[dict[str, object]] = [{"id": "start", "type": "trigger", "position": {"x": 0, "y": 0}, **trigger}]
    edges = []
    for index, action in enumerate(actions, start=1):
        nodes.append(
            {"id": f"step{index}", "type": "action", "position": {"x": 0, "y": index * 140}, "action": action}
        )
        edges.append({"source": "start" if index == 1 else f"step{index - 1}", "target": f"step{index}"})
    return AutomationInput.model_validate({"name": name, "draft": {"nodes": nodes, "edges": edges}})


def main() -> None:
    settings = get_settings()
    if settings.is_deployed or not os.environ.get("FIRESTORE_EMULATOR_HOST"):
        raise SystemExit("Seeding only runs against the local emulators. Set FIRESTORE_EMULATOR_HOST.")

    now = [datetime.now(UTC)]
    queue = MemoryQueue()
    base = build_container(settings, queue)
    # Tasks run inline and time is controlled, so past conversations get realistic timestamps.
    c = Container(settings, replace(base.adapters, cache=MemoryCache()), clock=lambda: now[0])

    def drain() -> None:
        queue.drain(lambda name, payload: run_task(c, name, payload))

    ensure_user(ADMIN, "Demo Platform Admin", {"super_admin": True})
    owner_email, owner_name, _ = ACCOUNTS[0]
    owner = Principal(uid=ensure_user(owner_email, owner_name), email=owner_email, name=owner_name, email_verified=True)
    if c.identity.memberships_for(owner.uid):
        print("The demo business already exists. Restart the emulators to start again.")
        return

    present = now[0]
    now[0] = present - timedelta(days=7)
    business = c.businesses.create(owner, BusinessCreate(name="Ceylon Threads (Demo)", industry="retail"))
    ctx = TenantContext(business_id=business.id, uid=owner.uid, role=Role.OWNER, email=owner_email)
    c.businesses.patch(business.id, {"is_demo": True})
    c.billing.update_subscription(
        business.id, limit_overrides={}, feature_flags={"lead_forms": True, "website_import": True}
    )
    c.businesses.update(
        ctx,
        BusinessUpdate(
            description="A demonstration clothing shop. All data is synthetic.",
            contact=ContactDetails(phone="+94 11 000 0000", email="hello@demo.example", address="Colombo"),
            opening_hours=[OpeningInterval(day=d, opens="09:00", closes="18:00") for d in range(6)],
            delivery_info="Delivery costs LKR 400.00 within Colombo and LKR 600.00 elsewhere in Sri Lanka.",
            return_policy="Unworn items can be exchanged within 7 days with the bill.",
            payment_methods=["Cash on delivery", "Bank transfer"],
            ai=AISettings(instructions="Be warm and brief. Suggest a size guide when customers ask about fit."),
        ),
    )
    for email, name, role in ACCOUNTS[1:]:
        uid = ensure_user(email, name)
        member = Membership(
            id=f"{business.id}_{uid}", business_id=business.id, uid=uid, role=role, email=email, name=name
        )
        c.adapters.store.set(membership_path(business.id, uid), plain(member))

    c.channels.connect(
        ctx, NumberConnect(phone_number_id=PHONE_NUMBER_ID, waba_id=WABA_ID, access_token=SIMULATED_TOKEN)
    )
    c.campaigns.connect(ctx, MarketingConnect(access_token=SIMULATED_TOKEN, page_id="300000000000001"))
    template = c.channels.templates.create(
        MessageTemplate(
            id="demo_followup", business_id=business.id, name="order_help", language="en", category="UTILITY",
            body="Hello from Ceylon Threads. Do you still need help with your enquiry?",
            status=TemplateStatus.APPROVED, waba_id=WABA_ID,
        )
    )

    products = {}
    for name, description, category, price, discount, colours in PRODUCTS:
        product = ProductInput.model_validate(
            {
                "name": name, "description": description, "category": category, "price_minor": price,
                "discount_percent": discount,
                "variants": [
                    {"size": size, "colour": colour, "sku": f"{name[:3]}-{colour[:2]}-{size}".upper(), "stock": 12}
                    for colour in colours
                    for size in ("S", "M", "L")
                ],
            }
        )
        products[name] = c.catalog.save_product(ctx, product)
    c.knowledge.add_text(
        ctx,
        TextKnowledge(
            title="Size guide", kind="faq",
            text="Size S fits a 36 inch chest.\nSize M fits a 38 inch chest.\nSize L fits a 40 inch chest.",
        ),
    )
    drain()

    workflows = [
        automation(
            "Follow up quiet leads", {"trigger": "message_received"},
            [
                {
                    "kind": "schedule_followup", "delay_minutes": 120,
                    "text": "Is there anything else you would like to know?",
                },
                {"kind": "schedule_followup", "delay_minutes": 1440, "template_id": template.id},
                {
                    "kind": "schedule_followup", "delay_minutes": 4320, "template_id": template.id,
                    "only_interested": True,
                },
            ],
        ),
        automation(
            "Tag advertisement leads", {"trigger": "ad_lead_created"},
            [{"kind": "add_tag", "tag": "from-ad"}, {"kind": "notify_staff", "text": "New lead from an advertisement"}],
        ),
        automation(
            "Alert on wholesale enquiries", {"trigger": "keyword_detected", "keywords": ["wholesale", "bulk"]},
            [{"kind": "add_tag", "tag": "wholesale"}, {"kind": "notify_staff", "text": "Wholesale enquiry received"}],
        ),
    ]
    for workflow in workflows:
        c.automations.publish(ctx, c.automations.create(ctx, workflow).id)

    secret = settings.meta_app_secret.get_secret_value()
    for days_ago, sender, name, ad_id, messages in CONVERSATIONS:
        for index, text in enumerate(messages):
            now[0] = present - timedelta(days=days_ago) + timedelta(minutes=index * 3)
            payload = text_message(
                text, phone_number_id=PHONE_NUMBER_ID, sender=sender, name=name, at=now[0],
                referral=ad_referral(ad_id) if ad_id and index == 0 else None,
            )
            body = json.dumps(payload, ensure_ascii=False).encode()
            c.intake.accept(body, sign(body, secret))
            now[0] += timedelta(seconds=20)
            drain()

    buyer = c.crm.referenced_by_phone(business.id, CONVERSATIONS[0][1])
    if buyer:
        now[0] = present - timedelta(days=5)
        shirt = products["Linen Shirt"]
        order = c.catalog.create_order(
            ctx,
            OrderCreate(
                customer_id=buyer.id, delivery_fee_minor=40000, payment_method="Cash on delivery",
                items=[CartItem(product_id=shirt.id, variant_id=shirt.variants[1].id, quantity=2)],
                delivery=DeliveryDetails(
                    recipient=buyer.name, phone="94700000001", address="1 Synthetic Road, Colombo"
                ),
            ),
        )
        c.catalog.update_order(ctx, order.id, OrderUpdate(status=OrderStatus.CONFIRMED))
        drain()

    now[0] = present
    c.campaigns.sync_spend(business.id)
    print("Seeded the demo business. Every record is synthetic.")
    print(f"Sign in with any of these, using the password {PASSWORD!r}:")
    for email, _, role in ACCOUNTS:
        print(f"  {email} ({role.value})")
    print(f"  {ADMIN} (platform admin)")


if __name__ == "__main__":
    main()
