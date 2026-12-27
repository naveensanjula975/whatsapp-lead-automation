"""Cache and rate-limit port, backed by Redis or memory."""

import time
from typing import Any, Protocol

import redis

from app.core.errors import RateLimited
from app.core.logging import get_logger

log = get_logger("cache")
# Written by the worker each minute. It disappears when background work stops.
HEARTBEAT_KEY = "heartbeat:background"
HEARTBEAT_SECONDS = 300


class Cache(Protocol):
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, value: str, ttl_seconds: int) -> None: ...
    def hit(self, key: str, window_seconds: int) -> int:
        """Count a hit in the current window and return the running total."""
        ...

    def ping(self) -> bool: ...


class MemoryCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[Any, float]] = {}

    def get(self, key: str) -> str | None:
        value, expires = self._data.get(key, (None, 0.0))
        return value if expires > time.monotonic() else None

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._data[key] = (value, time.monotonic() + ttl_seconds)

    def hit(self, key: str, window_seconds: int) -> int:
        count, expires = self._data.get(key, (0, 0.0))
        now = time.monotonic()
        if expires <= now:
            count, expires = 0, now + window_seconds
        self._data[key] = (count + 1, expires)
        return int(count + 1)

    def ping(self) -> bool:
        return True


class RedisCache:
    def __init__(self, url: str) -> None:
        self._redis: Any = redis.Redis.from_url(
            url, decode_responses=True, socket_timeout=2, socket_connect_timeout=2
        )

    def get(self, key: str) -> str | None:
        try:
            value = self._redis.get(key)
        except redis.RedisError:
            log.warning("cache_unavailable", operation="get")
            return None
        return str(value) if value is not None else None

    def set(self, key: str, value: str, ttl_seconds: int) -> None:
        try:
            self._redis.set(key, value, ex=ttl_seconds)
        except redis.RedisError:
            log.warning("cache_unavailable", operation="set")

    def hit(self, key: str, window_seconds: int) -> int:
        pipe = self._redis.pipeline()
        pipe.incr(key)
        pipe.expire(key, window_seconds, nx=True)
        return int(pipe.execute()[0])

    def ping(self) -> bool:
        try:
            return bool(self._redis.ping())
        except redis.RedisError:
            return False


class RateLimiter:
    def __init__(self, cache: Cache) -> None:
        self._cache = cache

    def check(self, scope: str, limit: int, window_seconds: int = 60) -> None:
        try:
            used = self._cache.hit(f"rl:{scope}", window_seconds)
        except redis.RedisError:
            # Availability over strictness: auth and tenancy checks still apply.
            log.warning("rate_limiter_unavailable")
            return
        if used > limit:
            raise RateLimited("Too many requests. Try again shortly.")
