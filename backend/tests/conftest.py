"""Shared fixtures. Every external system is replaced by an in-memory adapter."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.container import Adapters, Container
from app.core.errors import Unauthenticated
from app.main import create_app
from app.modules.ai.provider import MockEmbedder, MockModel
from app.modules.businesses.models import Business, BusinessCreate, BusinessUpdate
from app.modules.catalog import Product, ProductInput
from app.modules.identity.models import Membership, Principal, Role, TenantContext
from app.modules.identity.service import membership_path
from app.modules.knowledge.index import BruteForceIndex
from app.modules.marketing_api import MockMarketing
from app.modules.messaging.models import Conversation, Message, NumberConnect
from app.modules.messaging.provider import MockWhatsApp
from app.modules.messaging.webhooks import sign
from app.platform.cache import MemoryCache
from app.platform.files import MemoryFiles
from app.platform.memory_store import MemoryStore
from app.platform.queue import MemoryQueue
from app.platform.repository import plain
from app.worker.handlers import run_task
from scripts.payloads import text_message

START = datetime(2026, 3, 2, 6, 0, tzinfo=UTC)  # Monday 11:30 in Colombo.
NUMBER = "100000000000001"
CUSTOMER = "94771234567"


class FakeAuth:
    """Tokens look like `uid` or `uid|flag|flag`."""

    def __init__(self) -> None:
        self.revoked: list[str] = []
        self.disabled: dict[str, bool] = {}

    def verify(self, token: str) -> Principal:
        uid, *flags = token.split("|")
        if uid == "invalid":
            raise Unauthenticated("Sign in again to continue")
        return Principal(
            uid=uid, email=f"{uid}@example.com", name=uid.title(), email_verified="unverified" not in flags,
            is_super_admin="super" in flags,
        )

    def revoke_sessions(self, uid: str) -> None:
        self.revoked.append(uid)

    def set_disabled(self, uid: str, disabled: bool) -> None:
        self.disabled[uid] = disabled


class World:
    """A test harness around the container: controls time, delivers webhooks, runs tasks."""

    def __init__(self) -> None:
        self.now = START
        self.store = MemoryStore()
        self.queue = MemoryQueue()
        self.whatsapp = MockWhatsApp()
        self.model = MockModel()
        self.auth = FakeAuth()
        self.files = MemoryFiles()
        self.settings = Settings(_env_file=None, environment="testing", embedding_dimensions=128)
        self.c = Container(
            self.settings,
            Adapters(
                store=self.store, queue=self.queue, cache=MemoryCache(), files=self.files, auth=self.auth,
                whatsapp=self.whatsapp, chat_model=self.model, embedder=MockEmbedder(128),
                marketing=MockMarketing(), vector_index=BruteForceIndex(self.store),
            ),
            clock=lambda: self.now,
        )

    def drain(self) -> None:
        self.queue.drain(lambda name, payload: run_task(self.c, name, payload))

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)

    def principal(self, uid: str) -> Principal:
        return self.auth.verify(uid)

    def business(self, owner: str = "owner", number: str | None = NUMBER) -> tuple[Business, TenantContext]:
        business = self.c.businesses.create(self.principal(owner), BusinessCreate(name=f"{owner} shop"))
        ctx = TenantContext(business_id=business.id, uid=owner, role=Role.OWNER, email=f"{owner}@example.com")
        if number:
            self.c.channels.connect(
                ctx, NumberConnect(phone_number_id=number, waba_id="200000000000001", access_token="test-token-value")
            )
        return self.c.businesses.get(business.id), ctx

    def member(self, business_id: str, uid: str, role: Role) -> TenantContext:
        member = Membership(id=f"{business_id}_{uid}", business_id=business_id, uid=uid, role=role)
        self.store.set(membership_path(business_id, uid), plain(member))
        return TenantContext(business_id=business_id, uid=uid, role=role)

    def product(self, ctx: TenantContext, **changes: Any) -> Product:
        data = {
            "name": "Linen Shirt", "price_minor": 499000,
            "variants": [{"id": "m-white", "size": "M", "colour": "White", "stock": 5}],
        }
        return self.c.catalog.save_product(ctx, ProductInput.model_validate({**data, **changes}))

    def update(self, ctx: TenantContext, **changes: Any) -> Business:
        return self.c.businesses.update(ctx, BusinessUpdate.model_validate(changes))

    def deliver(self, payload: dict[str, Any], *, drain: bool = True) -> int:
        body = json.dumps(payload, ensure_ascii=False).encode()
        accepted = self.c.intake.accept(body, sign(body, self.settings.meta_app_secret.get_secret_value()))
        if drain:
            self.drain()
        return accepted

    def receive(self, text: str, *, drain: bool = True, sender: str = CUSTOMER, **options: Any) -> int:
        payload = text_message(
            text, sender=sender, name="Amaya", at=self.now,
            phone_number_id=options.pop("phone_number_id", NUMBER), **options,
        )
        return self.deliver(payload, drain=drain)

    def conversation(self, business_id: str) -> Conversation:
        rows = self.c.outbound.conversations.list(business_id).items
        assert len(rows) == 1
        return rows[0]

    def outgoing(self, business_id: str) -> list[Message]:
        rows = self.c.outbound.messages.list(business_id, descending=False, limit=100).items
        return [m for m in rows if m.direction == "out"]

    def totals(self, business_id: str) -> dict[str, float]:
        day = self.now.date()
        return self.c.analytics.report(business_id, day - timedelta(days=30), day + timedelta(days=1)).totals


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
def client(world: World) -> TestClient:
    return TestClient(create_app(world.c), raise_server_exceptions=False)


@pytest.fixture
def as_user() -> Callable[[str], dict[str, str]]:
    return lambda token: {"Authorization": f"Bearer {token}"}
