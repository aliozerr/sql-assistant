from __future__ import annotations


class AbuseGuardError(ValueError):
    """Raised when an expensive operation exceeds configured guardrails."""


def require_text_within_limit(
    value: str,
    *,
    field_name: str,
    max_chars: int,
) -> None:
    """Reject text inputs that exceed an expensive operation's character limit."""

    if len(value.strip()) > max_chars:
        raise AbuseGuardError(f"{field_name} exceeds the configured character limit.")


def normalize_bounded_limit(
    limit: int,
    *,
    max_limit: int,
) -> int:
    """Return a positive limit capped to the configured maximum."""

    if max_limit < 1:
        raise AbuseGuardError("maximum limit must be positive.")
    if limit < 1:
        raise AbuseGuardError("limit must be positive.")
    return max(1, min(limit, max_limit))
