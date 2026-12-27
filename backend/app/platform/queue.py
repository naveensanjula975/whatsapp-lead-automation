"""Background-task port and domain events."""

import random
from collections import deque
from collections.abc import Callable
from enum import StrEnum
from typing import Any, Protocol

from pydantic import BaseModel, Field

from app.core.util import new_id


class TaskQueue(Protocol):
    def enqueue(self, name: str, payload: dict[str, Any], *, delay_seconds: float = 0) -> None: ...


class MemoryQueue:
    """Collects tasks so tests can run them explicitly and deterministically."""

    def __init__(self) -> None:
        self.items: deque[tuple[str, dict[str, Any]]] = deque()

    def enqueue(self, name: str, payload: dict[str, Any], *, delay_seconds: float = 0) -> None:
        self.items.append((name, payload))

    def drain(self, run: Callable[[str, dict[str, Any]], None], *, maximum: int = 200) -> int:
        done = 0
        while self.items:
            if done >= maximum:
                raise RuntimeError("Queue did not settle: possible infinite loop")
            name, payload = self.items.popleft()
            run(name, payload)
            done += 1
        return done


def backoff_seconds(attempt: int, retry_after: float | None = None, *, cap: float = 600) -> float:
    """Exponential backoff with full jitter; a provider's Retry-After is a lower bound."""
    ceiling = min(cap, 2.0 ** (attempt + 1))
    delay = random.uniform(ceiling / 2, ceiling)  # noqa: S311 - jitter, not cryptography
    return max(delay, retry_after or 0)


class Trigger(StrEnum):
    MESSAGE_RECEIVED = "message_received"
    AD_LEAD_CREATED = "ad_lead_created"
    KEYWORD_DETECTED = "keyword_detected"
    LEAD_STATUS_CHANGED = "lead_status_changed"
    CUSTOMER_INACTIVE = "customer_inactive"
    ORDER_CONFIRMED = "order_confirmed"
    APPOINTMENT_APPROACHING = "appointment_approaching"
    BUSINESS_HOURS_CHANGED = "business_hours_changed"


class DomainEvent(BaseModel):
    """`key` makes handling idempotent; `depth` counts how many automations led to this event."""

    key: str = Field(default_factory=new_id)
    type: Trigger
    business_id: str
    lead_id: str | None = None
    customer_id: str | None = None
    conversation_id: str | None = None
    message_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)
    depth: int = 0


class EventPublisher:
    def __init__(self, queue: TaskQueue) -> None:
        self._queue = queue

    def publish(self, event: DomainEvent) -> None:
        self._queue.enqueue("automation.dispatch", event.model_dump(mode="json"))
