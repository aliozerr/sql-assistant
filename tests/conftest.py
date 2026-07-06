from __future__ import annotations

from collections.abc import Iterator

import pytest

from sql_assistant.platform.observability.rate_limit_service import reset_rate_limits


@pytest.fixture(autouse=True)
def _reset_rate_limits() -> Iterator[None]:
    """Clear the in-process rate-limit buckets before each test.

    The limiter is module-global, so without this an earlier test's requests
    could exhaust a later test's per-user budget and cause spurious 429s.
    """

    reset_rate_limits()
    yield
