"""Authentication, permissions, tenant isolation, invitations and secret handling."""

import base64
import os

import pytest
from google.api_core.exceptions import ServiceUnavailable
from pydantic import ValidationError

from app.config import Settings
from app.container import build_container
from app.core.errors import AppError, Conflict, Forbidden, NotFound, RetryableError
from app.core.logging import redact
from app.modules.identity.models import InvitationCreate, Role
from app.modules.messaging.models import NumberConnect
from app.platform.queue import MemoryQueue
from app.platform.vault import CredentialCipher, build_cipher
from app.worker.handlers import run_task
from tests.conftest import NUMBER

API = "/api/v1"


def test_requires_a_valid_token(client, as_user):
    assert client.get(f"{API}/auth/session").status_code == 401
    assert client.get(f"{API}/auth/session", headers=as_user("invalid")).status_code == 401


def test_unverified_email_cannot_create_a_business(client, as_user):
    body = {"name": "My shop"}
    blocked = client.post(f"{API}/businesses", json=body, headers=as_user("new|unverified"))
    assert blocked.json()["error"]["code"] == "email_not_verified"
    created = client.post(f"{API}/businesses", json=body, headers=as_user("new"))
    assert created.status_code == 201
    session = client.get(f"{API}/auth/session", headers=as_user("new")).json()
    assert session["businesses"][0]["role"] == "owner"


READS = [
    "", "/members", "/leads", "/customers", "/conversations", "/products", "/orders", "/automations",
    "/knowledge", "/templates", "/integrations", "/notifications", "/billing/usage", "/audit-logs",
    "/analytics?start=2026-03-01&end=2026-03-02", "/campaigns?start=2026-03-01&end=2026-03-02",
]


@pytest.mark.parametrize("path", READS)
def test_no_access_to_another_business(client, as_user, world, path):
    first, _ = world.business("alice")
    world.business("bob", number=None)
    url = f"{API}/businesses/{first.id}{path}"
    assert client.get(url, headers=as_user("alice")).status_code == 200
    foreign = client.get(url, headers=as_user("bob"))
    missing = client.get(f"{API}/businesses/doesnotexist{path}", headers=as_user("bob"))
    # Identical answers, so business ids cannot be probed.
    assert (foreign.status_code, foreign.json()["error"]["message"]) == (404, missing.json()["error"]["message"])
    assert client.get(url, headers=as_user("admin|super")).status_code == 404


def test_ids_from_another_business_are_not_found(client, as_user, world):
    first, _ = world.business("alice")
    second, _ = world.business("bob", number=None)
    world.receive("Hello")
    conversation = world.conversation(first.id)
    base = f"{API}/businesses/{second.id}"
    for path in (f"/conversations/{conversation.id}", f"/leads/{conversation.lead_id}",
                 f"/customers/{conversation.customer_id}", f"/conversations/{conversation.id}/messages"):
        assert client.get(base + path, headers=as_user("bob")).status_code == 404


def test_role_permissions(client, as_user, world):
    business, _ = world.business("alice")
    for uid, role in (("mia", Role.MANAGER), ("sam", Role.SALES_AGENT), ("sue", Role.SUPPORT_AGENT)):
        world.member(business.id, uid, role)
    base = f"{API}/businesses/{business.id}"
    expected = {
        "/billing/usage": {"alice": 200, "mia": 403, "sam": 403, "sue": 403},
        "/integrations": {"alice": 200, "mia": 200, "sam": 403, "sue": 403},
        "/automations": {"alice": 200, "mia": 200, "sam": 403, "sue": 403},
        "/leads/export": {"alice": 200, "mia": 200, "sam": 403, "sue": 403},
        "/conversations": {"alice": 200, "mia": 200, "sam": 200, "sue": 200},
    }
    for path, results in expected.items():
        for uid, status in results.items():
            assert client.get(base + path, headers=as_user(uid)).status_code == status, (path, uid)
    lead = {"name": "Test", "phone": "+94771112223"}
    assert client.post(f"{base}/leads", json=lead, headers=as_user("sue")).status_code == 403
    assert client.post(f"{base}/leads", json=lead, headers=as_user("sam")).status_code == 201


def test_removed_member_loses_access(client, as_user, world):
    business, ctx = world.business("alice")
    world.member(business.id, "sam", Role.SALES_AGENT)
    url = f"{API}/businesses/{business.id}/leads"
    assert client.get(url, headers=as_user("sam")).status_code == 200
    world.c.identity.remove_member(ctx, "sam")
    assert client.get(url, headers=as_user("sam")).status_code == 404


def test_privilege_escalation_is_blocked(world):
    business, owner = world.business("alice")
    manager = world.member(business.id, "mia", Role.MANAGER)
    world.member(business.id, "sam", Role.SALES_AGENT)
    for attempt in (
        lambda: world.c.identity.change_role(manager, "sam", Role.OWNER),
        lambda: world.c.identity.change_role(manager, "mia", Role.OWNER),
        lambda: world.c.identity.remove_member(manager, "alice"),
        lambda: world.c.identity.invite(manager, InvitationCreate(email="x@example.com", role=Role.MANAGER)),
    ):
        with pytest.raises(Forbidden):
            attempt()
    with pytest.raises(Conflict):
        world.c.identity.remove_member(owner, "alice")


def test_invitation_only_works_once_for_the_invited_address(world):
    business, ctx = world.business("alice")
    _, url = world.c.identity.invite(ctx, InvitationCreate(email="sam@example.com", role=Role.SALES_AGENT))
    token = url.split("token=")[1]
    assert token not in str(world.store._docs), "only a hash of the token may be stored"
    with pytest.raises(Forbidden):
        world.c.identity.accept_invitation(world.principal("eve"), token)
    with pytest.raises(Forbidden):
        world.c.identity.accept_invitation(world.principal("sam|unverified"), token)
    assert world.c.identity.accept_invitation(world.principal("sam"), token).role == Role.SALES_AGENT
    with pytest.raises(NotFound):
        world.c.identity.accept_invitation(world.principal("sam"), token)


def test_expired_invitation(world):
    _, ctx = world.business("alice")
    _, url = world.c.identity.invite(ctx, InvitationCreate(email="sam@example.com", role=Role.SALES_AGENT))
    world.advance(days=8)
    with pytest.raises(NotFound):
        world.c.identity.accept_invitation(world.principal("sam"), url.split("token=")[1])


def test_admin_routes_need_the_super_admin_claim(client, as_user, world):
    world.business("alice")
    assert client.get(f"{API}/admin/overview", headers=as_user("alice")).status_code == 403
    overview = client.get(f"{API}/admin/overview", headers=as_user("root|super"))
    assert overview.json()["businesses"] == 1


def test_suspended_business_is_blocked(client, as_user, world):
    business, _ = world.business("alice")
    client.patch(f"{API}/admin/businesses/{business.id}", json={"suspended": True}, headers=as_user("root|super"))
    response = client.get(f"{API}/businesses/{business.id}/leads", headers=as_user("alice"))
    assert response.json()["error"]["code"] == "business_suspended"
    world.receive("Hello")
    assert world.whatsapp.sent == []


def test_a_number_cannot_be_taken_by_another_business(world):
    world.business("alice")
    _, bob = world.business("bob", number=None)
    request = NumberConnect(phone_number_id=NUMBER, waba_id="200000000000001", access_token="another-token")
    with pytest.raises(Conflict):
        world.c.channels.connect(bob, request)


def test_access_tokens_are_encrypted_and_never_returned(client, as_user, world):
    business, _ = world.business("alice")
    assert "test-token-value" not in str(world.store._docs)
    assert world.c.channels.credentials(business.id, NUMBER).access_token.get_secret_value() == "test-token-value"
    response = client.get(f"{API}/businesses/{business.id}/integrations", headers=as_user("alice"))
    assert "token" not in response.text


def test_cipher_rotates_keys_and_binds_context():
    old, new = os.urandom(32), os.urandom(32)
    sealed = CredentialCipher([old]).encrypt("value", "business-a")
    rotated = CredentialCipher([new, old])
    assert rotated.decrypt(sealed, "business-a") == "value"
    with pytest.raises(AppError):
        rotated.decrypt(sealed, "business-b")
    with pytest.raises(AppError):
        CredentialCipher([new]).decrypt(sealed, "business-a")
    with pytest.raises(ValueError, match="32 bytes"):
        build_cipher(base64.b64encode(b"short").decode())


def deployed(**changes):
    """Settings that a deployed environment accepts, unless `changes` breaks them."""
    base = {
        "environment": "staging", "meta_app_secret": "a", "meta_webhook_verify_token": "b",
        "credential_encryption_keys": base64.b64encode(os.urandom(32)).decode(),
        "frontend_url": "https://app.example.com", "cors_origins": ["https://app.example.com"],
        "redis_url": "rediss://redis.internal:6379/0",
    }
    return Settings(_env_file=None, **{**base, **changes})


def test_production_refuses_development_settings():
    with pytest.raises(ValidationError, match="META_APP_SECRET"):
        Settings(_env_file=None, environment="production")


@pytest.mark.parametrize(
    ("changes", "problem"),
    [
        ({"frontend_url": "http://localhost:3000"}, "FRONTEND_URL"),
        ({"cors_origins": ["http://app.example.com"]}, "CORS_ORIGINS"),
        ({"cors_origins": ["*"]}, "CORS_ORIGINS"),
        ({"redis_url": "redis://localhost:6379/0"}, "REDIS_URL"),
        ({"environment": "production"}, "VECTOR_BACKEND"),
        ({"environment": "production", "vector_backend": "firestore"}, "mock providers"),
    ],
)
def test_deployed_settings_must_be_complete(changes, problem):
    assert deployed().is_deployed
    with pytest.raises(ValidationError, match=problem):
        deployed(**changes)


def test_development_mode_refuses_a_real_firebase_project(monkeypatch):
    monkeypatch.delenv("FIRESTORE_EMULATOR_HOST", raising=False)
    with pytest.raises(RuntimeError, match="only runs against the Firebase emulators"):
        build_container(Settings(_env_file=None), MemoryQueue())


def test_deployed_mode_refuses_the_auth_emulator(monkeypatch):
    monkeypatch.setenv("FIREBASE_AUTH_EMULATOR_HOST", "localhost:9099")
    with pytest.raises(RuntimeError, match="deployed environment"):
        build_container(deployed(), MemoryQueue())


def test_an_outage_of_a_connected_service_is_reported_as_temporary(client, as_user, world, monkeypatch):
    for error in (RetryableError("firebase_auth_unavailable"), ServiceUnavailable("firestore")):

        def fail(_token, error=error):
            raise error

        monkeypatch.setattr(world.auth, "verify", fail)
        response = client.get(f"{API}/auth/session", headers=as_user("alice"))
        assert (response.status_code, response.json()["error"]["code"]) == (503, "temporarily_unavailable")


def test_background_health_follows_the_worker(client, as_user, world):
    url = f"{API}/health/background"
    assert client.get(url).status_code == 503
    run_task(world.c, "followups.due", {})
    assert client.get(url).json() == {"status": "ok", "checks": {"background_work": True}}
    health = client.get(f"{API}/admin/health", headers=as_user("root|super")).json()
    assert (health["background_work"], health["failed_webhooks"]) == (True, 0)


def test_logs_hide_secrets_and_message_content():
    clean = redact(
        {"access_token": "abc", "text": "hello", "nested": {"phone": "94771234567"},
         "note": "used Bearer abc.def", "input_tokens": 12, "status": "sent"}
    )
    assert "abc" not in str(clean)
    assert "94771234567" not in str(clean)
    assert (clean["input_tokens"], clean["status"], clean["text"]) == (12, "sent", "[redacted]")


def test_validation_errors_do_not_echo_input(client, as_user, world):
    business, _ = world.business("alice", number=None)
    response = client.post(
        f"{API}/businesses/{business.id}/integrations/whatsapp", headers=as_user("alice"),
        json={"phone_number_id": "bad", "waba_id": "bad", "access_token": "super-secret-value"},
    )
    assert response.status_code == 422
    assert "super-secret-value" not in response.text


def test_response_headers_and_request_id(client):
    response = client.get(f"{API}/health/live", headers={"X-Request-ID": "request-12345"})
    assert response.headers["x-request-id"] == "request-12345"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_rate_limit(client, as_user, world):
    world.settings.rate_limit_per_minute = 3
    codes = [client.get(f"{API}/auth/session", headers=as_user("fast")).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
