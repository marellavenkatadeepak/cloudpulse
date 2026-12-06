"""Database-backed fixed-window rate limiting.

Counters live in a small ``rate_limit_counters`` table so that limits are shared
by every serverless instance pointing at the same database. If the database is
unavailable the limiter degrades to a per-process in-memory fallback rather than
failing requests.
"""
from __future__ import annotations

import logging
import os
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request
from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)

_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS rate_limit_counters (
    bucket_key VARCHAR(255) NOT NULL,
    window_start BIGINT NOT NULL,
    hits INTEGER NOT NULL,
    PRIMARY KEY (bucket_key, window_start)
)
"""
_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS ix_rate_limit_counters_window
    ON rate_limit_counters (window_start)
"""
_PRUNE_INTERVAL_SECONDS = 300
_DB_COOLDOWN_SECONDS = 30


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()
        self._engine: Engine | None = None
        self._table_ready = False
        self._last_prune = 0.0
        self._cooldown_until = 0.0

    # -- configuration ---------------------------------------------------
    def configure(self, engine: Engine | None) -> None:
        """Attach the SQLAlchemy engine used for shared counters."""
        self._engine = engine
        self._table_ready = False
        self._cooldown_until = 0.0

    # -- public API ------------------------------------------------------
    def allow(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        if limit <= 0:
            return True, 0
        window_seconds = max(1, int(window_seconds))
        try:
            shared = self._allow_shared(key, limit, window_seconds)
        except Exception:  # noqa: BLE001 - a limiter outage must not break requests
            self._cooldown_until = time.monotonic() + _DB_COOLDOWN_SECONDS
            logger.warning("Shared rate limiter unavailable; using in-process fallback", exc_info=True)
            shared = None
        if shared is not None:
            return shared
        return self._allow_local(key, limit, window_seconds)

    def reset(self) -> None:
        """Clear local counters and, when configured, the shared table."""
        with self._lock:
            self._hits.clear()
        engine = self._engine
        if engine is None:
            return
        try:
            self._ensure_table(engine)
            with engine.begin() as connection:
                connection.execute(text("DELETE FROM rate_limit_counters"))
        except Exception:  # noqa: BLE001
            logger.debug("Could not clear shared rate-limit counters", exc_info=True)

    # -- shared (database) implementation --------------------------------
    def _allow_shared(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int] | None:
        engine = self._engine
        if engine is None or time.monotonic() < self._cooldown_until:
            return None
        now = int(time.time())
        window_start = now - (now % window_seconds)
        self._ensure_table(engine)
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO rate_limit_counters (bucket_key, window_start, hits) "
                    "VALUES (:key, :window_start, 1) "
                    "ON CONFLICT (bucket_key, window_start) "
                    "DO UPDATE SET hits = rate_limit_counters.hits + 1"
                ),
                {"key": key, "window_start": window_start},
            )
            hits = connection.execute(
                text(
                    "SELECT hits FROM rate_limit_counters "
                    "WHERE bucket_key = :key AND window_start = :window_start"
                ),
                {"key": key, "window_start": window_start},
            ).scalar_one()
            self._maybe_prune(connection, window_start, window_seconds)
        if hits > limit:
            return False, max(1, window_start + window_seconds - now)
        return True, 0

    def _ensure_table(self, engine: Engine) -> None:
        if self._table_ready:
            return
        with engine.begin() as connection:
            connection.execute(text(_TABLE_DDL))
            connection.execute(text(_INDEX_DDL))
        self._table_ready = True

    def _maybe_prune(self, connection, window_start: int, window_seconds: int) -> None:
        now_monotonic = time.monotonic()
        if now_monotonic - self._last_prune < _PRUNE_INTERVAL_SECONDS:
            return
        self._last_prune = now_monotonic
        connection.execute(
            text("DELETE FROM rate_limit_counters WHERE window_start < :cutoff"),
            {"cutoff": window_start - window_seconds},
        )

    # -- local (in-process) fallback -------------------------------------
    def _allow_local(self, key: str, limit: int, window_seconds: int) -> tuple[bool, int]:
        now = time.monotonic()
        threshold = now - window_seconds
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] < threshold:
                hits.popleft()
            if len(hits) >= limit:
                retry_after = max(1, int(hits[0] + window_seconds - now))
                return False, retry_after
            hits.append(now)
        return True, 0


LIMITER = RateLimiter()


def configure(engine: Engine | None) -> None:
    """Attach the database engine used for shared counters."""
    LIMITER.configure(engine)


def client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def enforce(request: Request, bucket: str, limit: int, window_seconds: int) -> None:
    allowed, retry_after = LIMITER.allow(f"{bucket}:{client_ip(request)}", limit, window_seconds)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many requests. Please slow down and try again shortly.",
            headers={"Retry-After": str(retry_after)},
        )


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)) or default)
    except ValueError:
        return default


def enforce_auth(request: Request) -> None:
    enforce(request, "auth", _int_env("RATE_LIMIT_AUTH", 60), _int_env("RATE_LIMIT_WINDOW_SECONDS", 60))
