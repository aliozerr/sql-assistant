"""In-process request rate limiting (token bucket).

MVP scope: correct for a **single** backend replica. Each process keeps its own
buckets in memory, so a horizontally-scaled deploy multiplies the effective
limit by the replica count and loses its counters on restart. Swap
``_chat_rate_limiter`` for a Redis-backed bucket before scaling out; the
``enforce_chat_rate_limit`` call sites stay the same.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from dataclasses import dataclass
from math import ceil
from time import monotonic
from uuid import UUID

from fastapi import HTTPException, status

from sql_assistant.core.config import Settings


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: float


class InProcessRateLimiter:
    """A thread-safe token-bucket limiter keyed by an arbitrary string."""

    def __init__(self, max_keys: int = 50_000) -> None:
        # key -> (tokens, last_updated_monotonic)
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()
        self._max_keys = max_keys

    def acquire(
        self, key: str, *, capacity: float, refill_per_second: float
    ) -> RateLimitDecision:
        """Take one token from ``key``'s bucket, refilling for elapsed time."""

        now = monotonic()
        with self._lock:
            tokens, updated_at = self._buckets.get(key, (capacity, now))
            tokens = min(capacity, tokens + (now - updated_at) * refill_per_second)
            if tokens < 1.0:
                self._buckets[key] = (tokens, now)
                self._buckets.move_to_end(key)
                retry_after = (1.0 - tokens) / refill_per_second if refill_per_second > 0 else 0.0
                return RateLimitDecision(allowed=False, retry_after_seconds=retry_after)
            self._buckets[key] = (tokens - 1.0, now)
            self._buckets.move_to_end(key)
            while len(self._buckets) > self._max_keys:
                self._buckets.popitem(last=False)
            return RateLimitDecision(allowed=True, retry_after_seconds=0.0)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_chat_rate_limiter = InProcessRateLimiter()


def reset_rate_limits() -> None:
    """Clear all buckets (used for test isolation)."""

    _chat_rate_limiter.reset()


def enforce_chat_rate_limit(user_id: UUID, settings: Settings) -> None:
    """Raise HTTP 429 if a user exceeds the per-user chat request rate.

    Guards the LLM-backed chat endpoints, where an unbounded caller would burn
    tokens and starve other tenants. A non-positive ``chat_rate_limit_requests``
    disables the limit.
    """

    capacity = float(settings.chat_rate_limit_requests)
    if capacity <= 0:
        return
    decision = _chat_rate_limiter.acquire(
        f"chat:{user_id}",
        capacity=capacity,
        refill_per_second=capacity / float(settings.chat_rate_limit_window_seconds),
    )
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please slow down and try again shortly.",
            headers={"Retry-After": str(max(1, ceil(decision.retry_after_seconds)))},
        )
