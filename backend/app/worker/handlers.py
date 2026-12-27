"""Background task handlers. They know nothing about Celery, so tests can call them directly."""

from collections.abc import Callable
from datetime import timedelta
from typing import Any

from app.container import Container
from app.core.errors import NotFound
from app.core.logging import get_logger
from app.core.util import new_id
from app.modules.messaging.webhooks import StatusUpdate
from app.platform.cache import HEARTBEAT_KEY, HEARTBEAT_SECONDS
from app.platform.queue import DomainEvent

log = get_logger("worker")
KEEP_DEAD_LETTERS = timedelta(days=90)

type Payload = dict[str, Any]
type Handler = Callable[[Container, Payload], object]


def _simulate_statuses(c: Container, p: Payload) -> None:
    """Mock mode only: pretend WhatsApp delivered the message and the customer read it."""
    if not c.adapters.whatsapp.is_mock:
        return
    now = c.clock()
    for offset, status in enumerate(("delivered", "read")):
        update = StatusUpdate(wa_message_id=p["wa_message_id"], status=status, at=now + timedelta(seconds=offset))
        c.outbound.apply_status(p["business_id"], update)


def _run_due_followups(c: Container, _: Payload) -> None:
    # Beat queues this every minute, so a fresh heartbeat proves that Beat and a worker both run.
    c.adapters.cache.set(HEARTBEAT_KEY, c.clock().isoformat(), HEARTBEAT_SECONDS)
    for task in c.scheduler.due():
        c.adapters.queue.enqueue("followups.run", {"task_id": task.id})


HANDLERS: dict[str, Handler] = {
    "webhook.process": lambda c, p: c.inbound.process(p["event_id"]),
    "webhook.resubmit": lambda c, _: c.intake.resubmit_stalled(),
    "media.download": lambda c, p: c.inbound.download_media(p["business_id"], p["message_id"]),
    "message.send": lambda c, p: c.outbound.deliver(
        p["business_id"], p["message_id"], is_opt_out_confirmation=p.get("is_opt_out_confirmation", False)
    ),
    "simulate.statuses": _simulate_statuses,
    "ai.reply": lambda c, p: c.ai.reply(p["business_id"], p["conversation_id"], p["message_id"]),
    "automation.dispatch": lambda c, p: c.automations.dispatch(DomainEvent.model_validate(p)),
    "automation.scan": lambda c, _: c.automations.scan(),
    "followups.due": _run_due_followups,
    "followups.run": lambda c, p: c.automations.run_followup(p["task_id"]),
    "knowledge.process": lambda c, p: c.knowledge.process(p["business_id"], p["document_id"]),
    "ads.enrich": lambda c, p: c.campaigns.enrich(p["business_id"], p["ad_id"]),
    "ads.sync_spend": lambda c, p: c.campaigns.sync_spend(p["business_id"]),
    "ads.queue_spend_sync": lambda c, _: c.campaigns.queue_spend_sync(),
    "privacy.queue_retention": lambda c, _: c.privacy.queue_retention(),
    "privacy.expire": lambda c, p: c.privacy.expire(p["business_id"]),
    "privacy.expire_customer": lambda c, p: c.privacy.expire_customer(p["business_id"], p["customer_id"]),
}

# What must still happen when every retry has failed.
ON_EXHAUSTED: dict[str, Handler] = {
    "message.send": lambda c, p: c.outbound.fail(p["business_id"], p["message_id"], "retries_exhausted"),
    "ai.reply": lambda c, p: c.ai.give_up(p["business_id"], p["conversation_id"], p["message_id"]),
    "knowledge.process": lambda c, p: c.knowledge.fail(
        p["business_id"], p["document_id"], "Processing failed. Delete this item and try again."
    ),
    "webhook.process": lambda c, p: c.intake.finish(p["event_id"], "dead", "retries_exhausted"),
}


def run_task(container: Container, name: str, payload: Payload) -> None:
    HANDLERS[name](container, payload)


def dead_letter(container: Container, name: str, payload: Payload, error: Exception) -> None:
    """Record a task that will not be retried, then run its fallback."""
    entry_id = new_id()
    now = container.clock()
    # Only ids are kept. Domain events can carry other data.
    reference = {k: v for k, v in payload.items() if k.endswith("_id") and isinstance(v, str)}
    container.adapters.store.set(
        f"dead_letters/{entry_id}",
        {
            "id": entry_id, "task": name, "reference": reference, "error": type(error).__name__,
            "created_at": now, "expires_at": now + KEEP_DEAD_LETTERS,
        },
    )
    log.error("task_dead_lettered", task=name, error=type(error).__name__, dead_letter_id=entry_id)
    if fallback := ON_EXHAUSTED.get(name):
        try:
            fallback(container, payload)
        except NotFound:
            log.warning("dead_letter_target_missing", task=name)
