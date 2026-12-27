"""Durable scheduled follow-ups, stored in Firestore and polled by Celery Beat (ADR-0004)."""

from contextlib import suppress
from datetime import datetime, timedelta
from typing import Literal

from app.core.util import Clock, stable_id
from app.platform.repository import Entity, plain
from app.platform.store import DocumentExists, DocumentStore, Filter, Transaction, doc_path

COLLECTION = "scheduled_tasks"
LEASE = timedelta(minutes=5)
# A Firestore TTL policy on `expires_at` then removes finished tasks. Pending ones never expire.
KEEP_FINISHED = timedelta(days=30)

type TaskStatus = Literal["pending", "running", "done", "skipped", "cancelled", "failed"]


class ScheduledTask(Entity):
    """`anchor_at` is the customer's last message when this was scheduled. A later one cancels it."""

    business_id: str
    conversation_id: str
    customer_id: str
    lead_id: str | None = None
    automation_id: str | None = None
    run_id: str | None = None
    run_at: datetime
    anchor_at: datetime | None = None
    text: str | None = None
    template_id: str | None = None
    only_interested: bool = False
    status: TaskStatus = "pending"
    outcome: str | None = None


class FollowupScheduler:
    def __init__(self, store: DocumentStore, clock: Clock) -> None:
        self._store = store
        self._now = clock

    def schedule(self, task: ScheduledTask, key: str) -> ScheduledTask:
        task.id = stable_id("followup", key)
        # The document exists already when the same automation step ran before this retry.
        with suppress(DocumentExists):
            self._store.create(doc_path(COLLECTION, task.id), plain(task))
        return task

    def due(self, limit: int = 200) -> list[ScheduledTask]:
        now = self._now()
        page = self._store.query(
            COLLECTION, [Filter("status", "==", "pending"), Filter("run_at", "<=", now)],
            order_by="run_at", limit=limit,
        )
        # Tasks left "running" by a worker that died are picked up after their lease ends.
        stale = self._store.query(
            COLLECTION, [Filter("status", "==", "running"), Filter("updated_at", "<=", now - LEASE)],
            order_by="updated_at", limit=limit,
        )
        return [ScheduledTask.model_validate(d.data) for d in [*page.items, *stale.items]]

    def claim(self, task_id: str) -> ScheduledTask | None:
        """Atomically take a due task, so two workers can never run the same one."""
        path = doc_path(COLLECTION, task_id)
        now = self._now()

        def take(tx: Transaction) -> ScheduledTask | None:
            data = tx.get(path)
            task = ScheduledTask.model_validate(data) if data else None
            if not task:
                return None
            abandoned = task.status == "running" and task.updated_at <= now - LEASE
            if not abandoned and (task.status != "pending" or task.run_at > now):
                return None
            tx.update(path, {"status": "running", "updated_at": now})
            return task

        return self._store.run_transaction(take)

    def finish(self, task_id: str, status: TaskStatus, outcome: str) -> None:
        now = self._now()
        self._store.update(
            doc_path(COLLECTION, task_id),
            {"status": status, "outcome": outcome, "updated_at": now, "expires_at": now + KEEP_FINISHED},
        )

    def cancel_for_conversation(
        self, business_id: str, conversation_id: str, reason: str, *, anchored_before: datetime | None = None
    ) -> int:
        """`anchored_before` spares follow-ups that were scheduled by the message being processed."""
        return self._cancel(business_id, "conversation_id", conversation_id, reason, anchored_before)

    def cancel_for_customer(self, business_id: str, customer_id: str, reason: str) -> int:
        return self._cancel(business_id, "customer_id", customer_id, reason)

    def cancel_for_automation(self, business_id: str, automation_id: str, reason: str) -> int:
        return self._cancel(business_id, "automation_id", automation_id, reason)

    def cancel_for_run(self, business_id: str, run_id: str, reason: str) -> int:
        return self._cancel(business_id, "run_id", run_id, reason)

    def _cancel(
        self, business_id: str, field: str, value: str, reason: str, anchored_before: datetime | None = None
    ) -> int:
        filters = [
            Filter("business_id", "==", business_id), Filter(field, "==", value),
            Filter("status", "==", "pending"),
        ]
        matches: list[ScheduledTask] = []
        cursor: str | None = None
        while True:
            page = self._store.query(COLLECTION, filters, limit=200, cursor=cursor)
            matches.extend(ScheduledTask.model_validate(d.data) for d in page.items)
            cursor = page.next_cursor
            if not cursor:
                break
        if anchored_before:
            matches = [t for t in matches if t.anchor_at is None or t.anchor_at < anchored_before]
        for task in matches:
            self.finish(task.id, "cancelled", reason)
        return len(matches)

    def pending_for_conversation(self, business_id: str, conversation_id: str) -> list[ScheduledTask]:
        page = self._store.query(
            COLLECTION,
            [
                Filter("business_id", "==", business_id), Filter("conversation_id", "==", conversation_id),
                Filter("status", "==", "pending"),
            ],
            limit=50,
        )
        return sorted((ScheduledTask.model_validate(d.data) for d in page.items), key=lambda t: t.run_at)

    def forget_customer(self, business_id: str, customer_id: str) -> None:
        filters = [Filter("business_id", "==", business_id), Filter("customer_id", "==", customer_id)]
        while page := self._store.query(COLLECTION, filters, limit=200).items:
            for row in page:
                self._store.delete(doc_path(COLLECTION, row.id))
