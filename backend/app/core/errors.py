"""Application errors. Services raise these; the API layer turns them into standard responses."""

from typing import Any


class AppError(Exception):
    """A permanent failure with a client-safe message. Background tasks never retry these."""

    status = 500
    code = "internal_error"

    def __init__(self, message: str, *, code: str | None = None, details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details
        if code:
            self.code = code


class InvalidInput(AppError):
    status = 422
    code = "invalid_input"


class Unauthenticated(AppError):
    status = 401
    code = "unauthenticated"


class Forbidden(AppError):
    status = 403
    code = "forbidden"


class NotFound(AppError):
    status = 404
    code = "not_found"


class Conflict(AppError):
    status = 409
    code = "conflict"


class PolicyBlocked(AppError):
    """A message is not allowed by consent, messaging-window or frequency rules."""

    status = 409
    code = "messaging_policy_blocked"


class PlanLimitReached(AppError):
    status = 402
    code = "plan_limit_reached"


class RateLimited(AppError):
    status = 429
    code = "rate_limited"


class ProviderRejected(AppError):
    """An external provider permanently rejected a request."""

    status = 502
    code = "provider_rejected"


class RetryableError(Exception):
    """A transient failure. Background tasks retry with exponential backoff and jitter."""

    def __init__(self, message: str, *, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after
