"""Structured JSON logging with redaction of secrets and message content."""

import logging
import re
from collections.abc import MutableMapping
from typing import Any

import structlog

_SENSITIVE_KEYS = re.compile(
    r"token|secret|password|authorization|api_key|credential|^body$|^text$|^reply$|phone|email|wa_id",
    re.IGNORECASE,
)
# Counters such as `input_tokens` match "token" but are safe and useful.
_SAFE_KEYS = {"input_tokens", "output_tokens"}
_SENSITIVE_VALUES = re.compile(r"(EAA[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{16,}|Bearer\s+\S+)")


def redact(value: Any, key: str = "") -> Any:
    if key and key not in _SAFE_KEYS and _SENSITIVE_KEYS.search(key):
        return "[redacted]"
    if isinstance(value, dict):
        return {k: redact(v, str(k)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [redact(v) for v in value]
    if isinstance(value, str):
        return _SENSITIVE_VALUES.sub("[redacted]", value)
    return value


def _redact_processor(_: Any, __: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    return {k: redact(v, k) for k, v in event.items()}


def _add_severity(_: Any, __: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """Google Cloud Logging reads `severity`, so filters and alerts by level work."""
    event["severity"] = str(event.get("level", "info")).upper()
    return event


def _name_logger(_: Any, __: str, event: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    if "logger_name" in event:
        event["logger"] = event.pop("logger_name")
    return event


def configure_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(message)s")
    # HTTPX logs full URLs at INFO, which can carry query credentials.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            _add_severity,
            _name_logger,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.format_exc_info,
            _redact_processor,
            structlog.processors.EventRenamer("message"),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelNamesMapping()[level.upper()]),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> Any:
    # `logger` is a parameter of structlog's own functions, so the name travels under another key.
    return structlog.get_logger(logger_name=name)
