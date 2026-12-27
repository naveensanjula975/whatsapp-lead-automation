"""Inbox use cases: listing, takeover, notes and read state."""

from app.core.errors import AppError, InvalidInput, NotFound
from app.core.logging import get_logger
from app.core.util import Clock, new_id, search_term
from app.modules.audit import AuditLog
from app.modules.automation.scheduler import FollowupScheduler
from app.modules.businesses.models import Business
from app.modules.crm.service import CrmService
from app.modules.identity.models import TenantContext
from app.modules.messaging.models import (
    Conversation,
    ConversationFilters,
    ConversationUpdate,
    InternalNote,
    Message,
    Mode,
    Sender,
    TextContent,
)
from app.modules.messaging.outbound import OutboundService
from app.modules.notifications import NotificationService
from app.platform.files import FileStorage, validate_upload
from app.platform.repository import ListPage, TenantRepository, plain
from app.platform.store import Data, DocumentStore, Filter

log = get_logger("conversations")
SENDABLE_TYPES = {"image/jpeg", "image/png", "application/pdf", "video/mp4"}


class ConversationService:
    def __init__(
        self, store: DocumentStore, outbound: OutboundService, crm: CrmService, scheduler: FollowupScheduler,
        notifications: NotificationService, audit: AuditLog, files: FileStorage, clock: Clock,
        max_upload_bytes: int,
    ) -> None:
        self._outbound = outbound
        self._crm = crm
        self._scheduler = scheduler
        self._notifications = notifications
        self._audit = audit
        self._files = files
        self._now = clock
        self._max_upload = max_upload_bytes
        self.repo = outbound.conversations
        self.messages = outbound.messages
        self.notes = TenantRepository(store, InternalNote, "conversation_notes")

    def list(
        self, business_id: str, filters: ConversationFilters, *, limit: int, cursor: str | None
    ) -> ListPage[Conversation]:
        conditions = [
            Filter(name, "==", plain(value))
            for name in ("status", "mode", "assigned_to", "needs_human")
            if (value := getattr(filters, name)) is not None
        ]
        if filters.search:
            term = search_term(filters.search)
            if not term:
                return ListPage(items=[])
            conditions.append(Filter("search_tokens", "array_contains", term))
        return self.repo.list(business_id, conditions, order_by="last_message_at", limit=limit, cursor=cursor)

    def history(
        self, business_id: str, conversation_id: str, *, limit: int = 50, cursor: str | None = None
    ) -> ListPage[Message]:
        """Newest first."""
        self.repo.get(business_id, conversation_id)
        return self.messages.list(
            business_id, [Filter("conversation_id", "==", conversation_id)], limit=limit, cursor=cursor
        )

    def update(self, ctx: TenantContext, conversation_id: str, request: ConversationUpdate) -> Conversation:
        conversation = self.repo.get(ctx.business_id, conversation_id)
        sent = request.model_dump(exclude_unset=True)
        changes: Data = {}
        if sent.get("status"):
            changes["status"] = sent["status"]
            if sent["status"] == "resolved":
                changes |= {"needs_human": False, "awaiting_reply_since": None}
        if "assigned_to" in sent:
            changes["assigned_to"] = sent["assigned_to"]
        mode = sent.get("mode")
        if mode and mode != conversation.mode:
            changes["mode"] = mode
            if mode == Mode.AI:
                changes["needs_human"] = False
            else:
                self._scheduler.cancel_for_conversation(ctx.business_id, conversation_id, "human_takeover")
                if not conversation.assigned_to and "assigned_to" not in sent:
                    changes["assigned_to"] = ctx.uid
            self._audit.record(
                ctx.business_id, ctx.uid, "conversation.mode_changed", conversation_id,
                {"from": conversation.mode, "to": mode},
            )
        if changes:
            self.repo.patch(ctx.business_id, conversation_id, changes)
        return self.repo.get(ctx.business_id, conversation_id)

    def hand_over(
        self, business: Business, conversation: Conversation, *, reason: str, key: str, notice: str | None
    ) -> None:
        """Stop automation and call for a person. The notice goes out first, while AI is still in control."""
        if notice:
            try:
                self._outbound.send(
                    business, conversation, TextContent(text=notice), sender=Sender.SYSTEM, key=f"handover:{key}"
                )
            except AppError as exc:
                # A blocked courtesy notice must never stop the handover itself.
                log.info("handover_notice_skipped", business_id=business.id, code=exc.code)
        self.repo.patch(business.id, conversation.id, {"mode": Mode.HUMAN, "needs_human": True})
        self._scheduler.cancel_for_conversation(business.id, conversation.id, "human_takeover")
        self._notifications.notify(
            # No customer name: notifications outlive a customer's deletion request.
            business.id, "handover", "A conversation needs a person",
            link=f"/app/conversations?id={conversation.id}", key=f"handover:{key}",
        )
        if conversation.lead_id:
            self._crm.log(
                business.id, conversation.lead_id, "handover", f"Handed over: {reason.replace('_', ' ')}",
                "ai", key=f"handover:{key}",
            )

    def mark_read(self, business_id: str, conversation_id: str) -> None:
        self.repo.patch(business_id, conversation_id, {"unread_count": 0})

    def add_note(self, ctx: TenantContext, conversation_id: str, text: str) -> InternalNote:
        self.repo.get(ctx.business_id, conversation_id)
        return self.notes.create(
            InternalNote(
                business_id=ctx.business_id, conversation_id=conversation_id, author=ctx.uid, text=text,
                created_at=self._now(),
            )
        )

    def attachment_url(self, business_id: str, message_id: str) -> str:
        message = self.messages.get(business_id, message_id)
        if not message.attachment or not message.attachment.storage_path:
            raise NotFound("The attachment is not available yet")
        return self._files.signed_url(message.attachment.storage_path)

    def upload(self, business_id: str, conversation_id: str, content: bytes, content_type: str) -> tuple[str, str]:
        """Store a file to send. Returns (message kind, link that stays valid for a day)."""
        conversation = self.repo.get(business_id, conversation_id)
        extension = validate_upload(
            content, content_type, allowed=SENDABLE_TYPES, maximum=self._max_upload
        )
        path = f"businesses/{business_id}/customers/{conversation.customer_id}/outgoing/{new_id()}.{extension}"
        self._files.save(path, content, content_type)
        kind = {"image": "image", "video": "video"}.get(content_type.split("/")[0], "document")
        return kind, self._files.signed_url(path, minutes=24 * 60)

    def forget_customer(self, business_id: str, customer_id: str) -> None:
        """Erase conversations, messages, notes and media for one customer."""
        if not customer_id:
            raise InvalidInput("A customer is required")
        own = [Filter("customer_id", "==", customer_id)]
        for conversation in self.repo.all(business_id, own):
            notes = self.notes.all(business_id, [Filter("conversation_id", "==", conversation.id)])
            for note in notes:
                self.notes.delete(business_id, note.id)
            self.repo.delete(business_id, conversation.id)
        for message in self.messages.all(business_id, own, maximum=100_000):
            self.messages.delete(business_id, message.id)
        self._files.delete_prefix(f"businesses/{business_id}/customers/{customer_id}/")
