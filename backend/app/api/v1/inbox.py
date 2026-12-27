"""Conversations and messages."""

from typing import Annotated

from fastapi import APIRouter, Depends, UploadFile, status
from pydantic import BaseModel

from app.api.deps import Cursor, Limit, Services, requires
from app.modules.ai.engine import Suggestion
from app.modules.automation.scheduler import ScheduledTask
from app.modules.crm.models import NoteCreate
from app.modules.identity.models import Permission, TenantContext
from app.modules.messaging.models import (
    Conversation,
    ConversationFilters,
    ConversationUpdate,
    InternalNote,
    Message,
    Sender,
    SendRequest,
)
from app.platform.repository import ListPage
from app.platform.store import Filter

router = APIRouter(prefix="/businesses/{business_id}/conversations", tags=["conversations"])

Reader = Annotated[TenantContext, Depends(requires(Permission.CONVERSATIONS_READ))]
Replier = Annotated[TenantContext, Depends(requires(Permission.CONVERSATIONS_REPLY))]


class Url(BaseModel):
    url: str


class Uploaded(BaseModel):
    kind: str
    url: str


class Summary(BaseModel):
    summary: str


@router.get("")
def list_conversations(
    ctx: Reader, c: Services, filters: Annotated[ConversationFilters, Depends()], limit: Limit = 30,
    cursor: Cursor = None,
) -> ListPage[Conversation]:
    return c.conversations.list(ctx.business_id, filters, limit=limit, cursor=cursor)


@router.get("/{conversation_id}")
def get_conversation(conversation_id: str, ctx: Reader, c: Services) -> Conversation:
    return c.conversations.repo.get(ctx.business_id, conversation_id)


@router.patch("/{conversation_id}")
def update_conversation(
    conversation_id: str, request: ConversationUpdate, ctx: Replier, c: Services
) -> Conversation:
    """Change mode (take over or resume automation), assignment or status."""
    if request.assigned_to:
        c.identity.require_member(ctx.business_id, request.assigned_to)
    return c.conversations.update(ctx, conversation_id, request)


@router.post("/{conversation_id}/read", status_code=status.HTTP_204_NO_CONTENT)
def mark_read(conversation_id: str, ctx: Replier, c: Services) -> None:
    c.conversations.mark_read(ctx.business_id, conversation_id)


@router.get("/{conversation_id}/messages", tags=["messages"])
def list_messages(
    conversation_id: str, ctx: Reader, c: Services, limit: Limit = 50, cursor: Cursor = None
) -> ListPage[Message]:
    """Newest first."""
    return c.conversations.history(ctx.business_id, conversation_id, limit=limit, cursor=cursor)


@router.post("/{conversation_id}/messages", status_code=status.HTTP_202_ACCEPTED, tags=["messages"])
def send_message(conversation_id: str, request: SendRequest, ctx: Replier, c: Services) -> Message:
    """Queue a message. Delivery status arrives through the real-time listener."""
    conversation = c.conversations.repo.get(ctx.business_id, conversation_id)
    return c.outbound.send(
        c.businesses.get(ctx.business_id), conversation, request.content, sender=Sender.AGENT,
        sender_id=ctx.uid, key=f"agent:{request.idempotency_key}",
    )


@router.post("/{conversation_id}/uploads", status_code=status.HTTP_201_CREATED, tags=["messages"])
def upload(conversation_id: str, file: UploadFile, ctx: Replier, c: Services) -> Uploaded:
    c.limiter.check(f"upload:{ctx.uid}", 20)
    content = file.file.read(c.settings.max_upload_bytes + 1)
    kind, url = c.conversations.upload(ctx.business_id, conversation_id, content, file.content_type or "")
    return Uploaded(kind=kind, url=url)


@router.get("/{conversation_id}/messages/{message_id}/attachment", tags=["messages"])
def attachment(conversation_id: str, message_id: str, ctx: Reader, c: Services) -> Url:
    return Url(url=c.conversations.attachment_url(ctx.business_id, message_id))


@router.get("/{conversation_id}/notes")
def list_notes(conversation_id: str, ctx: Reader, c: Services, cursor: Cursor = None) -> ListPage[InternalNote]:
    return c.conversations.notes.list(
        ctx.business_id, [Filter("conversation_id", "==", conversation_id)], cursor=cursor
    )


@router.post("/{conversation_id}/notes", status_code=status.HTTP_201_CREATED)
def add_note(conversation_id: str, request: NoteCreate, ctx: Replier, c: Services) -> InternalNote:
    return c.conversations.add_note(ctx, conversation_id, request.text)


@router.get("/{conversation_id}/followups")
def list_followups(conversation_id: str, ctx: Reader, c: Services) -> list[ScheduledTask]:
    return c.scheduler.pending_for_conversation(ctx.business_id, conversation_id)


@router.delete("/{conversation_id}/followups", status_code=status.HTTP_204_NO_CONTENT)
def cancel_followups(conversation_id: str, ctx: Replier, c: Services) -> None:
    c.scheduler.cancel_for_conversation(ctx.business_id, conversation_id, "cancelled_by_agent")


@router.post("/{conversation_id}/suggestions")
def suggest_reply(conversation_id: str, ctx: Replier, c: Services) -> Suggestion:
    """Draft a reply for the agent to review. Nothing is sent."""
    c.limiter.check(f"suggest:{ctx.uid}", 20)
    return c.ai.suggest(ctx.business_id, conversation_id)


@router.post("/{conversation_id}/summary")
def summarise(conversation_id: str, ctx: Replier, c: Services) -> Summary:
    c.limiter.check(f"suggest:{ctx.uid}", 20)
    return Summary(summary=c.ai.summarise(ctx.business_id, conversation_id))
