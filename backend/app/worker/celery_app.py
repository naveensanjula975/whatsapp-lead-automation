"""Celery application: one generic task, retry policy and the Beat schedule."""

from functools import lru_cache
from typing import Any

import sentry_sdk
from celery import Celery, Task
from celery.schedules import crontab
from celery.signals import setup_logging, worker_process_init

from app.config import get_settings
from app.container import Container, build_container
from app.core.errors import AppError, RetryableError
from app.core.logging import configure_logging
from app.platform.queue import backoff_seconds
from app.worker.handlers import dead_letter, run_task

settings = get_settings()

celery_app = Celery("leadflow", broker=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    # Acknowledge after the work, so a lost worker's task is delivered again.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=300,
    task_soft_time_limit=270,
    broker_connection_retry_on_startup=True,
    # Must be longer than the longest retry delay, or Redis delivers tasks twice.
    # The connect timeout keeps webhooks quick when Redis cannot be reached.
    broker_transport_options={"visibility_timeout": 3600, "socket_connect_timeout": 5},
    timezone="UTC",
    beat_schedule={
        "due-followups": {"task": "leadflow.run", "schedule": 60, "args": ["followups.due", {}]},
        "resubmit-webhooks": {"task": "leadflow.run", "schedule": 120, "args": ["webhook.resubmit", {}]},
        "time-triggers": {"task": "leadflow.run", "schedule": 300, "args": ["automation.scan", {}]},
        "ad-spend": {"task": "leadflow.run", "schedule": 21600, "args": ["ads.queue_spend_sync", {}]},
        # A fixed time, because a daily interval would start again whenever Beat restarts.
        "retention": {
            "task": "leadflow.run", "schedule": crontab(hour=20, minute=30),
            "args": ["privacy.queue_retention", {}],
        },
    },
)


class CeleryQueue:
    def enqueue(self, name: str, payload: dict[str, Any], *, delay_seconds: float = 0) -> None:
        celery_app.send_task("leadflow.run", args=[name, payload], countdown=delay_seconds or None)


@lru_cache
def worker_container() -> Container:
    return build_container(settings, CeleryQueue())


@setup_logging.connect
def _configure_logging(**_: Any) -> None:
    configure_logging(settings.log_level)


@worker_process_init.connect
def _start_process(**_: Any) -> None:
    # Clients hold sockets, so each forked process builds its own.
    worker_container.cache_clear()
    if settings.sentry_dsn:
        sentry_sdk.init(
            settings.sentry_dsn, environment=settings.environment, send_default_pii=False,
            include_local_variables=False,
        )


@celery_app.task(bind=True, name="leadflow.run", max_retries=settings.max_task_retries)
def run(self: Task, name: str, payload: dict[str, Any]) -> None:
    container = worker_container()
    try:
        run_task(container, name, payload)
    except AppError as exc:
        # Permanent by definition: retrying cannot help.
        dead_letter(container, name, payload, exc)
    except Exception as exc:
        # Unexpected errors are often brief infrastructure faults, so they are retried too.
        if self.request.retries >= settings.max_task_retries:
            sentry_sdk.capture_exception(exc)
            dead_letter(container, name, payload, exc)
            return
        retry_after = exc.retry_after if isinstance(exc, RetryableError) else None
        raise self.retry(exc=exc, countdown=backoff_seconds(self.request.retries, retry_after)) from exc
