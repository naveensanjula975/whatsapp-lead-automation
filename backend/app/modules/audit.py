"""Append-only audit log. Details must hold identifiers, never message content or secrets."""

from typing import Any

from pydantic import Field

from app.core.logging import redact
from app.core.util import Clock
from app.platform.repository import Entity, TenantEntity, TenantRepository, plain
from app.platform.store import DocumentStore, doc_path


class AuditEntry(TenantEntity):
    actor: str
    action: str
    target: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class PlatformAuditEntry(Entity):
    actor: str
    action: str
    target: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class AuditLog:
    def __init__(self, store: DocumentStore, clock: Clock) -> None:
        self._store = store
        self._now = clock
        self.entries = TenantRepository(store, AuditEntry, "audit_logs")

    def record(
        self,
        business_id: str,
        actor: str,
        action: str,
        target: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        self.entries.create(
            AuditEntry(
                business_id=business_id,
                actor=actor,
                action=action,
                target=target,
                details=redact(plain(details or {})),
                created_at=self._now(),
            )
        )

    def record_platform(
        self, actor: str, action: str, target: str, details: dict[str, Any] | None = None
    ) -> None:
        entry = PlatformAuditEntry(
            actor=actor,
            action=action,
            target=target,
            details=redact(plain(details or {})),
            created_at=self._now(),
        )
        self._store.create(doc_path("platform_audit_logs", entry.id), plain(entry))
