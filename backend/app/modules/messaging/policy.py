"""WhatsApp messaging policy as pure functions, checked again at the moment of sending.

Meta's rules change. Confirm the current policy before launch: docs/META_SETUP.md lists what to check.
"""

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.modules.crm.models import ConsentStatus
from app.modules.messaging.models import AUTOMATED, MessageTemplate, Mode, Sender, TemplateStatus

SERVICE_WINDOW = timedelta(hours=24)
# Stop slightly early so a message queued near the limit does not arrive after it.
WINDOW_MARGIN = timedelta(minutes=2)

_STOP = {
    "stop", "unsubscribe", "opt out", "optout", "cancel messages", "stop messages",
    "නවත්වන්න", "එපා මැසේජ්", "පණිවිඩ එපා",
    "நிறுத்து", "நிறுத்தவும்", "செய்தி வேண்டாம்",
}
_START = {"start", "subscribe", "opt in", "optin", "ආරම්භ කරන්න", "தொடங்கு"}


def _normalise(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[.!?,'\"]", "", text)).strip().lower()


def is_opt_out(text: str) -> bool:
    """Match the whole message, so "don't stop" or "stop by the shop" is not an opt-out."""
    return _normalise(text) in _STOP


def is_opt_in(text: str) -> bool:
    return _normalise(text) in _START


def window_open(last_inbound_at: datetime | None, now: datetime) -> bool:
    return last_inbound_at is not None and now < last_inbound_at + SERVICE_WINDOW - WINDOW_MARGIN


@dataclass(frozen=True)
class SendContext:
    now: datetime
    sender: Sender
    consent: ConsentStatus
    mode: Mode
    last_inbound_at: datetime | None
    template: MessageTemplate | None = None
    is_template: bool = False
    automated_last_day: int = 0
    max_automated_per_day: int = 5
    marketing_last_week: int = 0
    max_marketing_per_week: int = 2
    # The single confirmation sent in response to an opt-out.
    is_opt_out_confirmation: bool = False


def blocked_reason(ctx: SendContext) -> str | None:
    """Return why a message must not be sent, or None if it may be."""
    if ctx.consent == ConsentStatus.OPTED_OUT and not ctx.is_opt_out_confirmation:
        return "customer_opted_out"

    if ctx.is_template:
        if ctx.template is None or ctx.template.status != TemplateStatus.APPROVED:
            return "template_not_approved"
        in_window = window_open(ctx.last_inbound_at, ctx.now)
        if ctx.template.category == "MARKETING" and ctx.consent != ConsentStatus.OPTED_IN:
            return "marketing_opt_in_required"
        if ctx.consent == ConsentStatus.UNKNOWN and not in_window:
            return "consent_required"
        if ctx.template.category == "MARKETING" and ctx.marketing_last_week >= ctx.max_marketing_per_week:
            return "marketing_frequency_limit"
    elif not window_open(ctx.last_inbound_at, ctx.now):
        return "messaging_window_closed"

    # A handover notice is a system message that goes out just after the mode changes.
    if ctx.sender in (Sender.AI, Sender.AUTOMATION) and ctx.mode != Mode.AI:
        return "human_controlled"
    if ctx.sender == Sender.AUTOMATION and ctx.automated_last_day >= ctx.max_automated_per_day:
        return "automation_frequency_limit"
    return None


REASON_TEXT: dict[str, str] = {
    "customer_opted_out": "This customer opted out of messages",
    "template_not_approved": "This template is not approved by Meta",
    "marketing_opt_in_required": "Marketing templates need the customer's explicit opt-in",
    "consent_required": "Record the customer's consent before messaging them first",
    "marketing_frequency_limit": "The weekly marketing limit for this customer was reached",
    "messaging_window_closed": "The 24-hour window has closed. Send an approved template instead.",
    "human_controlled": "A person is handling this conversation",
    "automation_frequency_limit": "The daily automation limit for this conversation was reached",
}

__all__ = [
    "AUTOMATED", "REASON_TEXT", "SERVICE_WINDOW", "SendContext", "blocked_reason",
    "is_opt_in", "is_opt_out", "window_open",
]
