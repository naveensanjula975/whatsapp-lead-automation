"""Conversations, messages, templates and WhatsApp numbers."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator

from app.platform.repository import TenantEntity


class Mode(StrEnum):
    AI = "ai"  # AI replies automatically
    ASSISTED = "assisted"  # AI drafts, a person sends
    HUMAN = "human"  # No automated replies until automation is resumed


class Sender(StrEnum):
    CUSTOMER = "customer"
    AGENT = "agent"
    AI = "ai"
    AUTOMATION = "automation"
    SYSTEM = "system"  # Compliance confirmations and handover notices


AUTOMATED = {Sender.AI, Sender.AUTOMATION, Sender.SYSTEM}


class MessageStatus(StrEnum):
    RECEIVED = "received"
    QUEUED = "queued"
    SENDING = "sending"
    SENT = "sent"
    DELIVERED = "delivered"
    READ = "read"
    FAILED = "failed"


# --- Outbound content, one model per WhatsApp message kind ---


class TextContent(BaseModel):
    kind: Literal["text"] = "text"
    text: str = Field(min_length=1, max_length=4096)


class MediaContent(BaseModel):
    kind: Literal["image", "document", "video"]
    url: HttpUrl
    caption: str | None = Field(None, max_length=1024)
    filename: str | None = Field(None, max_length=200)

    @field_validator("url")
    @classmethod
    def _https_only(cls, value: HttpUrl) -> HttpUrl:
        if value.scheme != "https":
            raise ValueError("Media links must use HTTPS")
        return value


class Choice(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=20)


class ButtonsContent(BaseModel):
    kind: Literal["buttons"] = "buttons"
    text: str = Field(min_length=1, max_length=1024)
    buttons: list[Choice] = Field(min_length=1, max_length=3)


class ListRow(BaseModel):
    id: str = Field(min_length=1, max_length=200)
    title: str = Field(min_length=1, max_length=24)
    description: str | None = Field(None, max_length=72)


class ListContent(BaseModel):
    kind: Literal["list"] = "list"
    text: str = Field(min_length=1, max_length=1024)
    button: str = Field(min_length=1, max_length=20)
    rows: list[ListRow] = Field(min_length=1, max_length=10)


class TemplateContent(BaseModel):
    kind: Literal["template"] = "template"
    template_id: str
    variables: list[Annotated[str, Field(min_length=1, max_length=1000)]] = Field(
        default_factory=list, max_length=20
    )


type Content = Annotated[
    TextContent | MediaContent | ButtonsContent | ListContent | TemplateContent, Field(discriminator="kind")
]


class Attachment(BaseModel):
    media_id: str
    mime_type: str | None = None
    filename: str | None = None
    storage_path: str | None = None


class Message(TenantEntity):
    conversation_id: str
    customer_id: str
    direction: Literal["in", "out"]
    sender: Sender
    sender_id: str | None = None
    kind: str = "text"
    text: str = ""
    content: Content | None = None
    attachment: Attachment | None = None
    status: MessageStatus
    wa_message_id: str | None = None
    error_code: str | None = None
    marketing: bool = False
    is_simulated: bool = False


class Conversation(TenantEntity):
    customer_id: str
    lead_id: str | None = None
    phone_number_id: str
    customer_name: str = ""
    customer_phone: str | None = None
    mode: Mode = Mode.AI
    status: Literal["open", "resolved"] = "open"
    needs_human: bool = False
    assigned_to: str | None = None
    unread_count: int = 0
    last_message_text: str = ""
    last_message_at: datetime
    last_inbound_at: datetime | None = None
    last_inbound_id: str | None = None
    first_inbound_id: str | None = None
    # Set when the customer writes and cleared by the first reply, to measure response time.
    awaiting_reply_since: datetime | None = None
    summary: str | None = None
    search_tokens: list[str] = Field(default_factory=list)
    is_synthetic: bool = False


class InternalNote(TenantEntity):
    conversation_id: str
    author: str
    text: str


class WhatsAppNumber(TenantEntity):
    """The id is Meta's phone number id. Access tokens live in the credential vault."""

    waba_id: str
    display_phone_number: str = ""
    verified_name: str = ""
    quality_rating: str | None = None
    is_mock: bool = False


class TemplateStatus(StrEnum):
    DRAFT = "draft"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    PAUSED = "paused"
    DISABLED = "disabled"


class MessageTemplate(TenantEntity):
    name: str
    language: str
    category: Literal["MARKETING", "UTILITY"]
    body: str
    variable_count: int = 0
    status: TemplateStatus = TemplateStatus.DRAFT
    waba_id: str
    meta_template_id: str | None = None
    rejection_reason: str | None = None


# --- Requests ---


class TemplateCreate(BaseModel):
    name: str = Field(pattern=r"^[a-z0-9_]{1,512}$")
    language: str = Field(pattern=r"^[a-z]{2,3}(_[A-Z]{2})?$")
    category: Literal["MARKETING", "UTILITY"]
    body: str = Field(min_length=1, max_length=1024)
    examples: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list)
    phone_number_id: str


class NumberConnect(BaseModel):
    phone_number_id: str = Field(pattern=r"^\d{5,30}$")
    waba_id: str = Field(pattern=r"^\d{5,30}$")
    access_token: str = Field(min_length=10, max_length=1000, repr=False)


class SendRequest(BaseModel):
    content: Content
    idempotency_key: str = Field(min_length=8, max_length=100)


class ConversationUpdate(BaseModel):
    mode: Mode | None = None
    status: Literal["open", "resolved"] | None = None
    assigned_to: str | None = None


class ConversationFilters(BaseModel):
    status: Literal["open", "resolved"] | None = None
    mode: Mode | None = None
    assigned_to: str | None = None
    needs_human: bool | None = None
    search: str | None = None
