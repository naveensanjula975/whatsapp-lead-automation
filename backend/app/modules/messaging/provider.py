"""WhatsApp provider port and the mock used in development and tests."""

from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, SecretStr

from app.core.util import new_id
from app.modules.messaging.models import Content, MessageTemplate, TemplateStatus


class Credentials(BaseModel):
    phone_number_id: str
    waba_id: str
    access_token: SecretStr


class Recipient(BaseModel):
    wa_id: str | None = None
    wa_user_id: str | None = None


class NumberInfo(BaseModel):
    display_phone_number: str
    verified_name: str
    quality_rating: str | None = None


class MediaFile(BaseModel):
    content: bytes
    mime_type: str


class RemoteTemplate(BaseModel):
    meta_template_id: str
    name: str
    language: str
    status: TemplateStatus
    category: str
    body: str = ""


class WhatsAppProvider(Protocol):
    """Raise RetryableError for transient failures and AppError for permanent ones."""

    is_mock: bool

    def send(
        self, creds: Credentials, to: Recipient, content: Content, template: MessageTemplate | None = None
    ) -> str:
        """Send one message and return WhatsApp's message id."""
        ...

    def fetch_media(self, creds: Credentials, media_id: str) -> MediaFile: ...
    def verify_number(self, creds: Credentials) -> NumberInfo:
        """Prove that the token controls this number within this WhatsApp Business Account."""
        ...

    def create_template(
        self, creds: Credentials, template: MessageTemplate, examples: list[str]
    ) -> tuple[str, TemplateStatus]: ...
    def list_templates(self, creds: Credentials) -> list[RemoteTemplate]: ...


@dataclass
class MockWhatsApp:
    """Sends nothing. Message ids start with `mock.` so simulated data is easy to spot."""

    is_mock: bool = True
    sent: list[tuple[Recipient, Content]] = field(default_factory=list)
    failures: list[Exception] = field(default_factory=list)  # Raised one at a time, for tests.

    def send(
        self, creds: Credentials, to: Recipient, content: Content, template: MessageTemplate | None = None
    ) -> str:
        if self.failures:
            raise self.failures.pop(0)
        self.sent.append((to, content))
        return f"mock.{new_id()}"

    def fetch_media(self, creds: Credentials, media_id: str) -> MediaFile:
        # A 1x1 transparent PNG.
        pixel = bytes.fromhex(
            "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
            "0000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
        )
        return MediaFile(content=pixel, mime_type="image/png")

    def verify_number(self, creds: Credentials) -> NumberInfo:
        return NumberInfo(
            display_phone_number=f"Simulated {creds.phone_number_id[-4:]}",
            verified_name="Simulated number",
            quality_rating="UNKNOWN",
        )

    def create_template(
        self, creds: Credentials, template: MessageTemplate, examples: list[str]
    ) -> tuple[str, TemplateStatus]:
        return f"mock.{new_id()}", TemplateStatus.APPROVED

    def list_templates(self, creds: Credentials) -> list[RemoteTemplate]:
        return []
