"""Webhook authentication, parsing and durable intake. Processing happens in the worker."""

import hashlib
import hmac
import json
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from app.core.errors import Forbidden, InvalidInput
from app.core.logging import get_logger
from app.core.util import Clock, stable_id
from app.modules.crm.models import Referral
from app.platform.queue import TaskQueue
from app.platform.repository import Entity, plain
from app.platform.store import DocumentExists, DocumentStore, Filter, doc_path

log = get_logger("webhooks")
COLLECTION = "webhook_events"
RESUBMIT_AFTER = timedelta(minutes=2)

type EventKind = Literal["message", "status", "template_status", "lead_form"]


class WebhookEvent(Entity):
    """`expires_at` drives a Firestore TTL policy, because payloads hold customer messages."""

    kind: EventKind
    route: str  # Phone number id, WhatsApp Business Account id or Facebook page id.
    payload: dict[str, Any]
    status: Literal["pending", "processed", "ignored", "dead"] = "pending"
    outcome: str | None = None
    expires_at: datetime


class InboundMessage(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    wa_message_id: str
    wa_id: str | None
    wa_user_id: str | None
    profile_name: str
    sent_at: datetime
    kind: str
    text: str = ""
    media_id: str | None = None
    mime_type: str | None = None
    filename: str | None = None
    referral: Referral | None = None


class StatusUpdate(BaseModel):
    wa_message_id: str
    status: str
    at: datetime
    error_code: str | None = None


def sign(raw_body: bytes, app_secret: str) -> str:
    return "sha256=" + hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()


def verify_signature(raw_body: bytes, header: str | None, app_secret: str) -> None:
    """Check X-Hub-Signature-256 against the exact bytes received."""
    expected = sign(raw_body, app_secret).encode()
    if not header or not hmac.compare_digest(expected, header.encode()):
        raise Forbidden("Invalid webhook signature")


def _timestamp(value: Any) -> datetime:
    return datetime.fromtimestamp(int(value), tz=UTC)


def parse_message(payload: dict[str, Any]) -> InboundMessage:
    message: dict[str, Any] = payload["message"]
    contact: dict[str, Any] = payload.get("contact") or {}
    kind = str(message.get("type", "unsupported"))
    content = message.get(kind)
    body: dict[str, Any] = content if isinstance(content, dict) else {}
    text = ""
    media_id = None
    match kind:
        case "text":
            text = body.get("body", "")
        case "button":
            text = body.get("text", "")
        case "interactive":
            reply = body.get(body.get("type", ""), {})
            text = reply.get("title", "")
        case "image" | "video" | "document" | "audio" | "sticker":
            text = body.get("caption", "")
            media_id = body.get("id")
        case "reaction":
            text = body.get("emoji", "")
        case "location":
            text = f"Location: {body.get('latitude')}, {body.get('longitude')}"

    sent_at = _timestamp(message["timestamp"])
    referral = None
    if raw := message.get("referral"):
        is_ad = raw.get("source_type") == "ad"
        referral = Referral(
            ad_id=raw.get("source_id") if is_ad else None,
            source_type=raw.get("source_type"),
            source_url=raw.get("source_url"),
            headline=raw.get("headline"),
            body=raw.get("body"),
            ctwa_clid=raw.get("ctwa_clid"),
            first_contact_at=sent_at,
        )
    return InboundMessage(
        wa_message_id=message["id"],
        wa_id=message.get("from") or contact.get("wa_id"),
        wa_user_id=message.get("from_user_id") or contact.get("user_id"),
        profile_name=(contact.get("profile") or {}).get("name", "")[:120],
        sent_at=sent_at,
        kind=kind,
        text=str(text or "")[:4096],
        media_id=media_id,
        mime_type=body.get("mime_type"),
        filename=body.get("filename"),
        referral=referral,
    )


def parse_status(payload: dict[str, Any]) -> StatusUpdate:
    errors = payload.get("errors") or []
    return StatusUpdate(
        wa_message_id=payload["id"], status=payload["status"], at=_timestamp(payload["timestamp"]),
        error_code=f"whatsapp_{errors[0].get('code')}" if errors else None,
    )


def split_events(body: dict[str, Any]) -> Iterator[tuple[EventKind, str, str, dict[str, Any]]]:
    """Yield (kind, route, deduplication key, payload) for each item in a delivery."""
    for entry in body.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value") or {}
            field = change.get("field")
            if field == "messages":
                route = str((value.get("metadata") or {}).get("phone_number_id", ""))
                contacts = value.get("contacts") or []
                for index, message in enumerate(value.get("messages") or []):
                    contact = _contact_for(message, contacts, index)
                    yield "message", route, message["id"], {"message": message, "contact": contact}
                for status in value.get("statuses") or []:
                    key = f"{status['id']}:{status['status']}:{status['timestamp']}"
                    yield "status", route, key, status
            elif field == "message_template_status_update":
                key = f"{value.get('message_template_id')}:{value.get('event')}:{entry.get('time')}"
                yield "template_status", str(entry.get("id", "")), key, value
            elif field == "leadgen":
                yield "lead_form", str(value.get("page_id", "")), str(value.get("leadgen_id")), value


def _contact_for(message: dict[str, Any], contacts: list[dict[str, Any]], index: int) -> dict[str, Any]:
    for contact in contacts:
        if message.get("from") and contact.get("wa_id") == message["from"]:
            return contact
        if message.get("from_user_id") and contact.get("user_id") == message["from_user_id"]:
            return contact
    return contacts[index] if index < len(contacts) else {}


class WebhookIntake:
    """Verify, store and queue. Storing first means a queue outage never loses a message."""

    def __init__(
        self, store: DocumentStore, queue: TaskQueue, clock: Clock, app_secret: str, retention_days: int
    ) -> None:
        self._store = store
        self._queue = queue
        self._now = clock
        self._secret = app_secret
        self._retention = timedelta(days=retention_days)

    def accept(self, raw_body: bytes, signature: str | None) -> int:
        verify_signature(raw_body, signature, self._secret)
        try:
            events = list(split_events(json.loads(raw_body)))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise InvalidInput("Malformed webhook payload") from exc
        accepted = 0
        now = self._now()
        for kind, route, key, payload in events:
            event = WebhookEvent(
                id=stable_id("webhook", kind, key), kind=kind, route=route, payload=payload,
                created_at=now, updated_at=now, expires_at=now + self._retention,
            )
            try:
                self._store.create(doc_path(COLLECTION, event.id), plain(event))
            except DocumentExists:
                continue  # Meta delivers at least once, so repeats are normal.
            self._submit(event.id)
            accepted += 1
        return accepted

    def _submit(self, event_id: str) -> None:
        try:
            self._queue.enqueue("webhook.process", {"event_id": event_id})
        except Exception:
            # The event is stored, so `resubmit_stalled` will pick it up.
            log.exception("webhook_enqueue_failed", event_id=event_id)

    def load(self, event_id: str) -> WebhookEvent | None:
        data = self._store.get(doc_path(COLLECTION, event_id))
        return WebhookEvent.model_validate(data) if data else None

    def finish(self, event_id: str, status: str, outcome: str = "") -> None:
        self._store.update(
            doc_path(COLLECTION, event_id), {"status": status, "outcome": outcome, "updated_at": self._now()}
        )

    def retry_dead(self) -> int:
        """Process events again after the cause of their failure was fixed. Handling is idempotent."""
        page = self._store.query(COLLECTION, [Filter("status", "==", "dead")], limit=200)
        for row in page.items:
            self.finish(row.id, "pending")
            self._submit(row.id)
        return len(page.items)

    def resubmit_stalled(self) -> int:
        cutoff = self._now() - RESUBMIT_AFTER
        page = self._store.query(
            COLLECTION, [Filter("status", "==", "pending"), Filter("updated_at", "<=", cutoff)],
            order_by="updated_at", limit=200,
        )
        for row in page.items:
            self._store.update(doc_path(COLLECTION, row.id), {"updated_at": self._now()})
            self._submit(row.id)
        return len(page.items)
