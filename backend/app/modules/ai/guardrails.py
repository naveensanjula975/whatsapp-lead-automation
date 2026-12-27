"""Deterministic checks applied to every AI reply before a customer can see it."""

import re
from decimal import Decimal, InvalidOperation

from app.modules.ai.schema import AIReply

_NUMBER = r"\d[\d,]*(?:\.\d+)?"
# The lookarounds stop "orders 5" from being read as "Rs 5".
_CURRENCY = r"(?<![A-Za-z])(?:LKR|Rs\.?|රුපියල්|රු\.?|ரூபாய்|ரூ\.?|USD|US\$|INR|EUR|GBP|[$€£₹])(?![A-Za-z])"
_MONEY = re.compile(
    rf"{_CURRENCY}\s*({_NUMBER})|({_NUMBER})\s*(?:/=|/-|{_CURRENCY}|rupees?\b|dollars?\b)", re.IGNORECASE
)
_PERCENT = re.compile(rf"({_NUMBER})\s*(?:%|percent\b|සියයට|சதவீதம்)", re.IGNORECASE)
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"')\]]+", re.IGNORECASE)

# Deliberately broad: a false match only means that a person answers instead.
_HEALTH = re.compile(
    r"\b(symptom\w*|diagnos\w*|medicine\w*|medication\w*|dos(?:e|age)\w*|prescri\w*|treat(?:ment)?\w*|"
    r"pain\w*|fever|infection\w*|pregnan\w*|disease\w*|illness\w*|blood|tablet\w*|allerg\w*|surgery|"
    r"cancer|diabet\w*|test results?)\b|බෙහෙත්|රෝග|වේදනා|උණ|ලෙඩ|மருந்து|நோய்|வலி|காய்ச்சல்",
    re.IGNORECASE,
)


def _numbers(pattern: re.Pattern[str], text: str) -> set[Decimal]:
    found: set[Decimal] = set()
    for match in pattern.finditer(text):
        raw = next(g for g in match.groups() if g).replace(",", "")
        try:
            found.add(Decimal(raw).normalize())
        except InvalidOperation:
            continue
    return found


def ungrounded(reply: str, facts: str) -> str | None:
    """Return why a reply states something the verified facts do not contain."""
    if _numbers(_MONEY, reply) - _numbers(_MONEY, facts):
        return "unverified_price"
    if _numbers(_PERCENT, reply) - _numbers(_PERCENT, facts):
        return "unverified_percentage"
    known = facts.lower()
    if any(url.rstrip(".,!?").lower() not in known for url in _URL.findall(reply)):
        return "unverified_link"
    return None


def mentions_health(text: str) -> bool:
    return bool(_HEALTH.search(text))


def handover_reason(reply: AIReply, *, facts: str, threshold: float, on_complaint: bool) -> str | None:
    """Decide whether a person must take over instead of sending the reply."""
    if reply.intent == "human_request":
        return "customer_asked_for_a_person"
    if reply.intent == "complaint" and on_complaint:
        return "complaint"
    if reply.requires_human or reply.suggested_action == "handover":
        return "ai_requested_handover"
    if reply.confidence < threshold:
        return "low_confidence"
    if not reply.reply.strip():
        return "empty_reply"
    return ungrounded(reply.reply, facts)
