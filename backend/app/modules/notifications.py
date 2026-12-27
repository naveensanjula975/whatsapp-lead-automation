"""In-app staff notifications."""

from app.core.errors import NotFound
from app.core.util import Clock, stable_id
from app.modules.identity.models import TenantContext
from app.platform.repository import ListPage, TenantEntity, TenantRepository
from app.platform.store import DocumentExists, DocumentStore, Filter


class Notification(TenantEntity):
    """`recipient` is a uid, or "team" for everyone in the business."""

    recipient: str = "team"
    kind: str
    title: str
    link: str | None = None
    read_by: list[str] = []


class NotificationService:
    def __init__(self, store: DocumentStore, clock: Clock) -> None:
        self._now = clock
        self.repo = TenantRepository(store, Notification, "notifications")

    def notify(
        self, business_id: str, kind: str, title: str, *, link: str | None = None,
        recipient: str = "team", key: str | None = None,
    ) -> None:
        """`key` prevents a retried task from notifying twice."""
        now = self._now()
        entry = Notification(
            business_id=business_id, kind=kind, title=title, link=link, recipient=recipient,
            created_at=now, updated_at=now,
        )
        if key:
            entry.id = stable_id("notification", key)
        try:
            self.repo.create(entry)
        except DocumentExists:
            return

    def list(self, ctx: TenantContext, cursor: str | None = None) -> ListPage[Notification]:
        return self.repo.list(
            ctx.business_id, [Filter("recipient", "in", ["team", ctx.uid])], limit=30, cursor=cursor
        )

    def mark_read(self, ctx: TenantContext, notification_id: str) -> None:
        entry = self.repo.get(ctx.business_id, notification_id)
        if entry.recipient not in ("team", ctx.uid):
            raise NotFound("Notification not found")
        if ctx.uid not in entry.read_by:
            self.repo.patch(ctx.business_id, notification_id, {"read_by": [*entry.read_by, ctx.uid]})
