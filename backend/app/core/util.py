"""Small dependency-free helpers shared by every module."""

import hashlib
import re
import secrets
from collections.abc import Callable
from datetime import UTC, datetime

type Clock = Callable[[], datetime]

_WORD = re.compile(r"[^\s,.;:!?()\[\]{}\"'<>/\\|]+")


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return secrets.token_hex(12)


def stable_id(*parts: str) -> str:
    """A deterministic document id, used wherever a write must be idempotent."""
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()[:32]


def normalise_phone(value: str) -> str:
    """Digits only, matching WhatsApp's `wa_id` format (country code, no plus sign)."""
    digits = re.sub(r"\D", "", value)
    return digits[2:] if digits.startswith("00") else digits


def search_tokens(*values: str | None, limit: int = 200) -> list[str]:
    """Lower-cased word prefixes. Firestore has no full-text search, so prefixes are stored."""
    tokens: dict[str, None] = {}
    for value in values:
        for word in _WORD.findall((value or "").lower()):
            for size in range(2, min(len(word), 15) + 1):
                tokens[word[:size]] = None
    return list(tokens)[:limit]


def search_term(query: str) -> str | None:
    """The single stored prefix that best narrows a search query."""
    words = [w[:15] for w in _WORD.findall(query.lower()) if len(w) >= 2]
    return max(words, key=len) if words else None


def mask_phone(value: str | None) -> str | None:
    return f"***{value[-4:]}" if value else None
