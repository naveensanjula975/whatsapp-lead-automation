"""FastAPI application factory."""

from typing import Any

import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from google.api_core import exceptions as gexc
from kombu.exceptions import OperationalError as QueueError
from starlette.exceptions import HTTPException

from app.api.v1 import account, automation, channels, commerce, crm, inbox, system
from app.config import get_settings
from app.container import Container, build_container
from app.core.errors import AppError, RetryableError
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RequestContextMiddleware

log = get_logger("api")
PREFIX = "/api/v1"
# Brief faults in providers, Firestore and the queue. Clients may try again.
UNAVAILABLE: tuple[type[Exception], ...] = (
    RetryableError, gexc.ServiceUnavailable, gexc.DeadlineExceeded, gexc.ResourceExhausted, gexc.RetryError,
    QueueError,
)


def error_response(
    request: Request, status: int, code: str, message: str, details: Any = None
) -> JSONResponse:
    """Every error has the same shape."""
    body = {
        "code": code, "message": message, "details": jsonable_encoder(details),
        "request_id": getattr(request.state, "request_id", None),
    }
    return JSONResponse({"error": body}, status_code=status)


def create_app(container: Container) -> FastAPI:
    settings = container.settings
    app = FastAPI(
        title="LeadFlow AI API",
        version="0.1.0",
        docs_url=None if settings.is_deployed else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_deployed else "/openapi.json",
    )
    app.state.container = container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.add_middleware(
        RequestContextMiddleware, max_body_bytes=settings.max_request_bytes, hsts=settings.is_deployed
    )

    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return error_response(request, exc.status, exc.code, exc.message, exc.details)

    def handle_unavailable(request: Request, exc: Exception) -> JSONResponse:
        log.warning("dependency_unavailable", error=type(exc).__name__)
        return error_response(
            request, 503, "temporarily_unavailable", "A connected service is busy. Try again shortly."
        )

    for unavailable in UNAVAILABLE:
        app.add_exception_handler(unavailable, handle_unavailable)

    @app.exception_handler(RequestValidationError)
    def handle_validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Leave out the submitted values: they may hold credentials or personal data.
        details = [{"field": ".".join(str(p) for p in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        return error_response(request, 422, "invalid_input", "Check the highlighted fields", details)

    @app.exception_handler(HTTPException)
    def handle_http(request: Request, exc: HTTPException) -> JSONResponse:
        return error_response(request, exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled_error", exc_info=exc)
        sentry_sdk.capture_exception(exc)
        return error_response(request, 500, "internal_error", "Something went wrong on our side")

    for router in (
        account.router, account.tenant, crm.router, inbox.router, commerce.router, automation.router,
        channels.router, system.webhooks, system.health, system.admin,
    ):
        app.include_router(router, prefix=PREFIX)
    return app


def build_app() -> FastAPI:
    """Entry point: `uvicorn app.main:build_app --factory`."""
    from app.worker.celery_app import CeleryQueue

    settings = get_settings()
    configure_logging(settings.log_level)
    if settings.sentry_dsn:
        sentry_sdk.init(
            settings.sentry_dsn, environment=settings.environment, send_default_pii=False,
            include_local_variables=False,
        )
    return create_app(build_container(settings, CeleryQueue()))
