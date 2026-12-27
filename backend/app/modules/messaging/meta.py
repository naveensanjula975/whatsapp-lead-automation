"""Official WhatsApp Business Cloud API adapter."""

from typing import Any
from urllib.parse import urlsplit

import httpx

from app.core.errors import InvalidInput, ProviderRejected, RetryableError
from app.core.logging import get_logger
from app.modules.messaging.models import (
    ButtonsContent,
    Content,
    ListContent,
    MediaContent,
    MessageTemplate,
    TemplateStatus,
    TextContent,
)
from app.modules.messaging.provider import Credentials, MediaFile, NumberInfo, Recipient, RemoteTemplate

log = get_logger("whatsapp")

# Rate limits and temporary faults. Every other Graph error is treated as permanent.
_TRANSIENT_CODES = {1, 2, 4, 80007, 130429, 131000, 131016, 131056, 133004}
_MEDIA_HOSTS = (".fbsbx.com", ".facebook.com", ".fbcdn.net", ".whatsapp.net")
_MAX_MEDIA_BYTES = 25 * 1024 * 1024


class UnknownSendOutcome(ProviderRejected):
    """The request left but no answer came back. Retrying could message the customer twice."""

    code = "unknown_send_outcome"


def graph_error(response: httpx.Response) -> Exception:
    """Map a Graph API error. Only the code is kept, because messages can echo personal data."""
    try:
        code = int(response.json()["error"]["code"])
    except (ValueError, KeyError, TypeError):
        code = 0
    log.warning("graph_error", status=response.status_code, graph_code=code)
    if response.status_code == 429 or response.status_code >= 500 or code in _TRANSIENT_CODES:
        header = response.headers.get("retry-after", "")
        return RetryableError(f"graph_{code}", retry_after=float(header) if header.isdigit() else None)
    return ProviderRejected("WhatsApp rejected the request", code=f"whatsapp_{code or response.status_code}")


def build_payload(to: Recipient, content: Content, template: MessageTemplate | None) -> dict[str, Any]:
    payload: dict[str, Any] = {"messaging_product": "whatsapp", "recipient_type": "individual"}
    if to.wa_id:
        payload["to"] = to.wa_id
    elif to.wa_user_id:
        payload["recipient"] = to.wa_user_id
    else:
        raise InvalidInput("The customer has no WhatsApp identity")

    if isinstance(content, TextContent):
        payload |= {"type": "text", "text": {"body": content.text, "preview_url": False}}
    elif isinstance(content, MediaContent):
        media: dict[str, Any] = {"link": str(content.url)}
        if content.caption:
            media["caption"] = content.caption
        if content.kind == "document" and content.filename:
            media["filename"] = content.filename
        payload |= {"type": content.kind, content.kind: media}
    elif isinstance(content, ButtonsContent):
        payload |= {
            "type": "interactive",
            "interactive": {
                "type": "button",
                "body": {"text": content.text},
                "action": {
                    "buttons": [{"type": "reply", "reply": b.model_dump()} for b in content.buttons]
                },
            },
        }
    elif isinstance(content, ListContent):
        rows = [r.model_dump(exclude_none=True) for r in content.rows]
        payload |= {
            "type": "interactive",
            "interactive": {
                "type": "list",
                "body": {"text": content.text},
                "action": {"button": content.button, "sections": [{"title": "Options", "rows": rows}]},
            },
        }
    else:
        if template is None:
            raise InvalidInput("The template is missing")
        components = []
        if content.variables:
            parameters = [{"type": "text", "text": v} for v in content.variables]
            components.append({"type": "body", "parameters": parameters})
        payload |= {
            "type": "template",
            "template": {
                "name": template.name, "language": {"code": template.language}, "components": components,
            },
        }
    return payload


class MetaWhatsApp:
    is_mock = False

    def __init__(self, graph_version: str, client: httpx.Client | None = None) -> None:
        self._base = f"https://graph.facebook.com/{graph_version}"
        self._http = client or httpx.Client(timeout=httpx.Timeout(20, connect=5), follow_redirects=False)

    def _call(
        self, method: str, path: str, creds: Credentials, *, sends_message: bool = False, **kwargs: Any
    ) -> dict[str, Any]:
        headers = {"Authorization": f"Bearer {creds.access_token.get_secret_value()}"}
        try:
            response = self._http.request(method, f"{self._base}/{path}", headers=headers, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout) as exc:
            raise RetryableError("graph_unreachable") from exc
        except httpx.TransportError as exc:
            if sends_message:
                raise UnknownSendOutcome("WhatsApp did not confirm the message") from exc
            raise RetryableError("graph_interrupted") from exc
        if response.is_error:
            raise graph_error(response)
        result: dict[str, Any] = response.json()
        return result

    def send(
        self, creds: Credentials, to: Recipient, content: Content, template: MessageTemplate | None = None
    ) -> str:
        result = self._call(
            "POST", f"{creds.phone_number_id}/messages", creds, sends_message=True,
            json=build_payload(to, content, template),
        )
        return str(result["messages"][0]["id"])

    def fetch_media(self, creds: Credentials, media_id: str) -> MediaFile:
        if not media_id.isdigit():
            raise InvalidInput("Invalid media id")
        info = self._call("GET", media_id, creds)
        url = str(info["url"])
        parts = urlsplit(url)
        # The access token goes to this URL, so only Meta's hosts are acceptable.
        if parts.scheme != "https" or not (parts.hostname or "").endswith(_MEDIA_HOSTS):
            raise ProviderRejected("Unexpected media host")
        headers = {"Authorization": f"Bearer {creds.access_token.get_secret_value()}"}
        chunks: list[bytes] = []
        size = 0
        try:
            with self._http.stream("GET", url, headers=headers) as response:
                if response.is_error:
                    raise RetryableError(f"media_{response.status_code}")
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > _MAX_MEDIA_BYTES:
                        raise ProviderRejected("The media file is too large", code="media_too_large")
                    chunks.append(chunk)
        except httpx.TransportError as exc:
            raise RetryableError("media_interrupted") from exc
        return MediaFile(content=b"".join(chunks), mime_type=str(info.get("mime_type", "")).split(";")[0])

    def verify_number(self, creds: Credentials) -> NumberInfo:
        numbers = self._call(
            "GET", f"{creds.waba_id}/phone_numbers", creds,
            params={"fields": "id,display_phone_number,verified_name,quality_rating", "limit": 100},
        )
        match = next((n for n in numbers.get("data", []) if n.get("id") == creds.phone_number_id), None)
        if not match:
            raise InvalidInput("This number does not belong to the WhatsApp Business Account")
        # Webhooks are delivered only for accounts the app is subscribed to.
        self._call("POST", f"{creds.waba_id}/subscribed_apps", creds)
        return NumberInfo(
            display_phone_number=match.get("display_phone_number", ""),
            verified_name=match.get("verified_name", ""),
            quality_rating=match.get("quality_rating"),
        )

    def create_template(
        self, creds: Credentials, template: MessageTemplate, examples: list[str]
    ) -> tuple[str, TemplateStatus]:
        body: dict[str, Any] = {"type": "BODY", "text": template.body}
        if examples:
            body["example"] = {"body_text": [examples]}
        result = self._call(
            "POST", f"{creds.waba_id}/message_templates", creds,
            json={
                "name": template.name, "language": template.language, "category": template.category,
                "components": [body],
            },
        )
        return str(result["id"]), parse_template_status(str(result.get("status", "PENDING")))

    def list_templates(self, creds: Credentials) -> list[RemoteTemplate]:
        rows: list[RemoteTemplate] = []
        params: dict[str, Any] = {"fields": "id,name,language,status,category,components", "limit": 100}
        for _ in range(20):
            page = self._call("GET", f"{creds.waba_id}/message_templates", creds, params=params)
            for item in page.get("data", []):
                body = next((c.get("text", "") for c in item.get("components", []) if c.get("type") == "BODY"), "")
                rows.append(
                    RemoteTemplate(
                        meta_template_id=str(item["id"]), name=item["name"], language=item["language"],
                        status=parse_template_status(item["status"]), category=item["category"], body=body,
                    )
                )
            after = page.get("paging", {}).get("cursors", {}).get("after")
            if not after or not page.get("paging", {}).get("next"):
                break
            params = {**params, "after": after}
        return rows


def parse_template_status(value: str) -> TemplateStatus:
    """Statuses this version does not know are treated as unusable, never as approved."""
    known = {
        "APPROVED": TemplateStatus.APPROVED,
        "PENDING": TemplateStatus.PENDING,
        "IN_APPEAL": TemplateStatus.PENDING,
        "REJECTED": TemplateStatus.REJECTED,
        "PAUSED": TemplateStatus.PAUSED,
    }
    return known.get(value.upper(), TemplateStatus.DISABLED)
