from __future__ import annotations

import pytest

from sql_assistant.platform.observability.abuse_guard_service import (
    AbuseGuardError,
    normalize_bounded_limit,
    require_text_within_limit,
)


def test_require_text_within_limit_allows_bounded_text() -> None:
    require_text_within_limit("  short question  ", field_name="question", max_chars=20)


def test_require_text_within_limit_rejects_expensive_text() -> None:
    with pytest.raises(AbuseGuardError, match="question exceeds"):
        require_text_within_limit("x" * 21, field_name="question", max_chars=20)


def test_normalize_bounded_limit_caps_to_safe_range() -> None:
    assert normalize_bounded_limit(20, max_limit=200) == 20
    assert normalize_bounded_limit(999, max_limit=200) == 200


def test_normalize_bounded_limit_rejects_invalid_limits() -> None:
    with pytest.raises(AbuseGuardError, match="limit must be positive"):
        normalize_bounded_limit(0, max_limit=200)
    with pytest.raises(AbuseGuardError, match="maximum limit must be positive"):
        normalize_bounded_limit(20, max_limit=0)
