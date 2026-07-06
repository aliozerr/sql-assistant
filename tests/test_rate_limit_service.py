from __future__ import annotations

import uuid

import pytest

from sql_assistant.core.config import Settings
from sql_assistant.platform.observability.rate_limit_service import (
    InProcessRateLimiter,
    enforce_chat_rate_limit,
)


def test_token_bucket_allows_up_to_capacity_then_blocks() -> None:
    limiter = InProcessRateLimiter()
    decisions = [
        limiter.acquire("k", capacity=3, refill_per_second=0.0) for _ in range(4)
    ]

    assert [d.allowed for d in decisions] == [True, True, True, False]
    assert decisions[-1].retry_after_seconds == 0.0  # refill 0 -> no retry estimate


def test_token_bucket_refills_over_time() -> None:
    limiter = InProcessRateLimiter()
    # Drain a 1-token bucket that refills 1/sec; the block reports a retry hint.
    assert limiter.acquire("k", capacity=1, refill_per_second=1.0).allowed is True
    blocked = limiter.acquire("k", capacity=1, refill_per_second=1.0)
    assert blocked.allowed is False
    assert 0.0 < blocked.retry_after_seconds <= 1.0


def test_buckets_are_isolated_per_key() -> None:
    limiter = InProcessRateLimiter()
    assert limiter.acquire("a", capacity=1, refill_per_second=0.0).allowed is True
    # A different key has its own full bucket.
    assert limiter.acquire("b", capacity=1, refill_per_second=0.0).allowed is True


def test_enforce_chat_rate_limit_raises_429_when_exhausted() -> None:
    settings = Settings(
        app_env="local", chat_rate_limit_requests=2, chat_rate_limit_window_seconds=60
    )
    user_id = uuid.uuid4()

    enforce_chat_rate_limit(user_id, settings)
    enforce_chat_rate_limit(user_id, settings)
    with pytest.raises(Exception) as excinfo:
        enforce_chat_rate_limit(user_id, settings)
    assert getattr(excinfo.value, "status_code", None) == 429


def test_enforce_chat_rate_limit_disabled_when_non_positive() -> None:
    settings = Settings(app_env="local", chat_rate_limit_requests=0)
    user_id = uuid.uuid4()

    for _ in range(50):
        enforce_chat_rate_limit(user_id, settings)  # never raises when disabled
