"""Webhook signatures, duplicates, ordering and retries."""

import json
from datetime import timedelta

import httpx
import pytest
from pydantic import SecretStr

from app.core.errors import RetryableError
from app.modules.messaging.meta import MetaWhatsApp, UnknownSendOutcome
from app.modules.messaging.models import MessageStatus, TextContent
from app.modules.messaging.provider import Credentials, Recipient
from app.modules.messaging.webhooks import sign
from app.platform.queue import backoff_seconds
from app.worker.handlers import dead_letter, run_task
from scripts.payloads import status_update, text_message
from tests.conftest import CUSTOMER, NUMBER

URL = "/api/v1/webhooks/whatsapp"


def body_for(world, text="Hello"):
    payload = text_message(text, phone_number_id=NUMBER, sender=CUSTOMER, name="Amaya", at=world.now)
    return json.dumps(payload).encode()


def test_verification_handshake(client, world):
    params = {"hub.mode": "subscribe", "hub.verify_token": "dev-verify-token", "hub.challenge": "12345"}
    ok = client.get(URL, params=params)
    assert (ok.status_code, ok.text) == (200, "12345")
    assert client.get(URL, params={**params, "hub.verify_token": "wrong"}).status_code == 403


def test_accepts_only_a_signature_over_the_exact_body(client, world):
    body = body_for(world)
    good = sign(body, "dev-app-secret")
    assert client.post(URL, content=body, headers={"X-Hub-Signature-256": good}).json() == {"accepted": 1}
    for signature in (None, "", "sha256=", good[:-1] + ("0" if good[-1] != "0" else "1"), sign(body, "other")):
        headers = {"X-Hub-Signature-256": signature} if signature is not None else {}
        assert client.post(URL, content=body, headers=headers).status_code == 403
    assert client.post(URL, content=body + b" ", headers={"X-Hub-Signature-256": good}).status_code == 403


def test_malformed_payload_is_rejected(client):
    for body in (b"not json", b'{"entry":[{"changes":[{"field":"messages","value":{"messages":[{}]}}]}]}'):
        headers = {"X-Hub-Signature-256": sign(body, "dev-app-secret")}
        assert client.post(URL, content=body, headers=headers).status_code == 422


def test_duplicate_delivery_is_processed_once(world):
    business, _ = world.business()
    payload = text_message("Hello", phone_number_id=NUMBER, sender=CUSTOMER, name="Amaya", at=world.now)
    assert world.deliver(payload) == 1
    assert world.deliver(payload) == 0
    assert world.conversation(business.id).unread_count == 1
    assert world.totals(business.id)["messages_in"] == 1
    assert len(world.outgoing(business.id)) == 1


def test_reprocessing_an_event_changes_nothing(world):
    """A worker can stop after doing the work but before recording it."""
    business, _ = world.business()
    world.receive("Hello")
    event_id = next(p.split("/")[1] for p in world.store._docs if p.startswith("webhook_events/"))
    before = (world.conversation(business.id).unread_count, len(world.whatsapp.sent), world.totals(business.id))
    world.c.intake.finish(event_id, "pending")
    run_task(world.c, "webhook.process", {"event_id": event_id})
    world.drain()
    assert before == (
        world.conversation(business.id).unread_count, len(world.whatsapp.sent), world.totals(business.id)
    )


def test_unknown_number_is_ignored(world):
    business, _ = world.business()
    world.receive("Hello", phone_number_id="999999999999")
    assert world.c.outbound.conversations.list(business.id).items == []


def test_events_survive_a_queue_outage(world, monkeypatch):
    business, _ = world.business()

    def broken(*_args, **_kwargs):
        raise ConnectionError("redis is down")

    with monkeypatch.context() as patch:
        patch.setattr(world.queue, "enqueue", broken)
        assert world.receive("Hello", drain=False) == 1
    world.advance(minutes=3)
    assert world.c.intake.resubmit_stalled() == 1
    world.drain()
    assert world.conversation(business.id).last_message_text


def test_an_administrator_can_retry_failed_webhooks(world, client, as_user):
    business, _ = world.business()
    world.receive("Hello", drain=False)
    _, payload = world.queue.items.popleft()
    dead_letter(world.c, "webhook.process", payload, RetryableError("x"))
    url = "/api/v1/admin/webhooks/retry"
    assert client.post(url, headers=as_user("owner")).status_code == 403
    assert client.post(url, headers=as_user("root|super")).json() == {"retried": 1}
    world.drain()
    assert world.conversation(business.id).unread_count == 1
    assert client.post(url, headers=as_user("root|super")).json() == {"retried": 0}


def test_username_customer_without_a_phone_number(world):
    """The same person is recognised by user id when the phone number is missing later."""
    business, _ = world.business()
    world.receive("Hello", user_id="user-1")
    world.advance(minutes=1)
    payload = text_message("Again", phone_number_id=NUMBER, sender="", name="Amaya", at=world.now, user_id="user-1")
    world.deliver(payload)
    assert world.c.crm.customers.count(business.id) == 1


def sent_message(world, business):
    return world.outgoing(business.id)[0]


def test_statuses_never_move_backwards(world):
    business, _ = world.business()
    world.receive("Hello")
    message = sent_message(world, business)
    assert message.status == MessageStatus.READ  # The mock provider simulates delivery.
    world.deliver(status_update(message.wa_message_id, "delivered", phone_number_id=NUMBER, at=world.now))
    assert sent_message(world, business).status == MessageStatus.READ
    assert world.totals(business.id)["messages_delivered"] == 1


def test_early_status_is_retried_then_ignored(world):
    world.business()
    world.deliver(status_update("wamid.unknown", "sent", phone_number_id=NUMBER, at=world.now), drain=False)
    with pytest.raises(RetryableError):
        world.drain()
    world.deliver(
        status_update("wamid.old", "sent", phone_number_id=NUMBER, at=world.now - timedelta(hours=1))
    )


def test_transient_send_failure_is_retried_and_sent_once(world):
    business, _ = world.business()
    world.whatsapp.failures = [RetryableError("graph_130429", retry_after=3)]
    world.receive("Hello", drain=False)
    with pytest.raises(RetryableError):
        world.drain()
    message = sent_message(world, business)
    assert message.status == MessageStatus.QUEUED
    run_task(world.c, "message.send", {"business_id": business.id, "message_id": message.id})
    run_task(world.c, "message.send", {"business_id": business.id, "message_id": message.id})
    assert len(world.whatsapp.sent) == 1


def test_a_send_interrupted_by_a_crash_is_reported_and_not_repeated(world):
    business, _ = world.business()
    world.receive("Hello")
    message = sent_message(world, business)
    task = {"business_id": business.id, "message_id": message.id}
    path = world.c.outbound.messages.path(business.id, message.id)
    world.store.update(path, {"status": "sending", "updated_at": world.now})
    with pytest.raises(RetryableError):
        run_task(world.c, "message.send", task)
    world.advance(minutes=6)
    run_task(world.c, "message.send", task)
    message = sent_message(world, business)
    assert (message.status, message.error_code) == (MessageStatus.FAILED, "unknown_send_outcome")
    assert len(world.whatsapp.sent) == 1


def test_exhausted_retries_reach_the_dead_letter_store(world):
    business, _ = world.business()
    world.receive("Hello")
    message = sent_message(world, business)
    payload = {"business_id": business.id, "message_id": message.id, "secret": "customer text"}
    dead_letter(world.c, "message.send", payload, RetryableError("x"))
    entry = world.store.query("dead_letters").items[0].data
    assert "secret" not in entry["reference"]
    assert entry["expires_at"] > entry["created_at"]
    assert sent_message(world, business).status == MessageStatus.FAILED


def test_backoff_grows_has_jitter_and_respects_retry_after():
    assert all(1 <= backoff_seconds(0) <= 2 for _ in range(50))
    assert all(16 <= backoff_seconds(4) <= 32 for _ in range(50))
    assert backoff_seconds(30) <= 600
    assert backoff_seconds(0, retry_after=45) == 45


CREDS = Credentials(phone_number_id=NUMBER, waba_id="2", access_token=SecretStr("secret-token"))


def meta(handler):
    return MetaWhatsApp("v24.0", httpx.Client(transport=httpx.MockTransport(handler)))


def test_meta_adapter_request_shape():
    seen = {}

    def handler(request):
        seen.update(url=str(request.url), auth=request.headers["authorization"], body=json.loads(request.content))
        return httpx.Response(200, json={"messages": [{"id": "wamid.1"}]})

    assert meta(handler).send(CREDS, Recipient(wa_id=CUSTOMER), TextContent(text="Hi")) == "wamid.1"
    assert seen["url"] == f"https://graph.facebook.com/v24.0/{NUMBER}/messages"
    assert seen["auth"] == "Bearer secret-token"
    assert seen["body"]["to"] == CUSTOMER
    assert seen["body"]["text"]["body"] == "Hi"


def test_meta_adapter_separates_transient_permanent_and_unknown_failures():
    def limited(_):
        return httpx.Response(400, json={"error": {"code": 130429}}, headers={"retry-after": "7"})

    with pytest.raises(RetryableError) as error:
        meta(limited).send(CREDS, Recipient(wa_id="1"), TextContent(text="Hi"))
    assert error.value.retry_after == 7

    def rejected(_):
        return httpx.Response(400, json={"error": {"code": 131026, "message": "to 94771234567"}})

    with pytest.raises(Exception, match="WhatsApp rejected the request") as permanent:
        meta(rejected).send(CREDS, Recipient(wa_id="1"), TextContent(text="Hi"))
    assert permanent.value.code == "whatsapp_131026"

    def silent(request):
        raise httpx.ReadTimeout("no answer", request=request)

    with pytest.raises(UnknownSendOutcome):
        meta(silent).send(CREDS, Recipient(wa_id="1"), TextContent(text="Hi"))


def test_media_token_is_only_sent_to_meta_hosts():
    def handler(request):
        assert request.url.host == "graph.facebook.com", "the token must not reach another host"
        return httpx.Response(200, json={"url": "https://evil.example/file", "mime_type": "image/png"})

    with pytest.raises(Exception, match="Unexpected media host"):
        meta(handler).fetch_media(CREDS, "123")
