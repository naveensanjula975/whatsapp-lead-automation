"""Meta webhooks, health checks and platform administration."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.api.deps import Cursor, Services, SuperAdmin
from app.core.errors import Forbidden
from app.core.logging import get_logger
from app.modules.admin import (
    BusinessAdminUpdate,
    BusinessSummary,
    DeadLetter,
    IntegrationHealth,
    PlatformOverview,
    SubscriptionAdminUpdate,
)
from app.modules.audit import PlatformAuditEntry
from app.modules.billing.service import Subscription
from app.modules.identity.models import User
from app.platform.cache import HEARTBEAT_KEY
from app.platform.repository import ListPage

log = get_logger("system")
webhooks = APIRouter(prefix="/webhooks", tags=["webhooks"])
health = APIRouter(prefix="/health", tags=["health"])
admin = APIRouter(prefix="/admin", tags=["admin"])


@webhooks.get("/whatsapp")
def verify_webhook(
    c: Services,
    mode: Annotated[str, Query(alias="hub.mode")] = "",
    token: Annotated[str, Query(alias="hub.verify_token")] = "",
    challenge: Annotated[str, Query(alias="hub.challenge", max_length=200)] = "",
) -> Response:
    """Meta calls this once, when the webhook is configured."""
    expected = c.settings.meta_webhook_verify_token.get_secret_value()
    if mode != "subscribe" or not hmac.compare_digest(token.encode(), expected.encode()):
        raise Forbidden("Verification failed")
    return Response(challenge, media_type="text/plain")


@webhooks.post("/whatsapp")
async def receive_webhook(
    request: Request, c: Services, x_hub_signature_256: Annotated[str | None, Header()] = None
) -> dict[str, int]:
    """Verify, store and queue. Replies quickly, because Meta retries slow webhooks."""
    raw_body = await request.body()  # The signature covers these exact bytes.
    accepted = await run_in_threadpool(c.intake.accept, raw_body, x_hub_signature_256)
    return {"accepted": accepted}


class Health(BaseModel):
    status: str
    checks: dict[str, bool] = {}


@health.get("/live")
def live() -> Health:
    return Health(status="ok")


@health.get("/ready")
def ready(c: Services, response: Response) -> Health:
    checks = {"redis": c.adapters.cache.ping(), "firestore": True}
    try:
        c.adapters.store.get("system/health")
    except Exception:
        log.exception("firestore_not_ready")
        checks["firestore"] = False
    if not all(checks.values()):
        response.status_code = 503
    return Health(status="ok" if all(checks.values()) else "unavailable", checks=checks)


@health.get("/background")
def background(c: Services, response: Response) -> Health:
    """For uptime monitors: fails when no worker or no scheduler has run for five minutes."""
    running = c.adapters.cache.get(HEARTBEAT_KEY) is not None
    if not running:
        response.status_code = 503
    return Health(status="ok" if running else "unavailable", checks={"background_work": running})


class Retried(BaseModel):
    retried: int


@admin.post("/webhooks/retry")
def retry_webhooks(user: SuperAdmin, c: Services) -> Retried:
    """Queue failed webhooks again, up to 200 at a time."""
    retried = c.intake.retry_dead()
    c.audit.record_platform(user.uid, "webhooks.retried", "webhook_events", {"count": retried})
    return Retried(retried=retried)


@admin.get("/overview")
def overview(_: SuperAdmin, c: Services) -> PlatformOverview:
    return c.admin.overview()


@admin.get("/health")
def integration_health(_: SuperAdmin, c: Services) -> IntegrationHealth:
    return c.admin.health()


@admin.get("/businesses")
def list_businesses(_: SuperAdmin, c: Services, cursor: Cursor = None) -> ListPage[BusinessSummary]:
    return c.admin.list_businesses(cursor)


@admin.patch("/businesses/{business_id}")
def update_business(
    business_id: str, request: BusinessAdminUpdate, user: SuperAdmin, c: Services
) -> BusinessSummary:
    return c.admin.update_business(user.uid, business_id, request)


@admin.patch("/businesses/{business_id}/subscription")
def update_subscription(
    business_id: str, request: SubscriptionAdminUpdate, user: SuperAdmin, c: Services
) -> Subscription:
    return c.admin.update_subscription(user.uid, business_id, request)


@admin.get("/users")
def list_users(_: SuperAdmin, c: Services, cursor: Cursor = None) -> ListPage[User]:
    return c.admin.list_users(cursor)


class UserAdminUpdate(BaseModel):
    disabled: bool


@admin.patch("/users/{uid}")
def update_user(uid: str, request: UserAdminUpdate, user: SuperAdmin, c: Services) -> User:
    return c.admin.set_user_disabled(user.uid, uid, request.disabled)


@admin.get("/logs")
def logs(_: SuperAdmin, c: Services, cursor: Cursor = None) -> ListPage[PlatformAuditEntry]:
    return c.admin.logs(cursor)


@admin.get("/dead-letters")
def dead_letters(_: SuperAdmin, c: Services, cursor: Cursor = None) -> ListPage[DeadLetter]:
    return c.admin.dead_letters(cursor)
