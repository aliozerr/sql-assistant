from __future__ import annotations

DEFAULT_PROMPT_TEXT_LIMIT = 240


def truncate_prompt_text(
    value: str,
    *,
    max_chars: int = DEFAULT_PROMPT_TEXT_LIMIT,
) -> str:
    """Return text bounded for prompt context payloads."""

    if max_chars < 1:
        return ""
    if len(value) <= max_chars:
        return value
    if max_chars <= 3:
        return value[:max_chars]
    return f"{value[: max_chars - 3]}..."


def sanitize_prompt_value(
    value: object,
    *,
    max_chars: int = DEFAULT_PROMPT_TEXT_LIMIT,
) -> object:
    """Return a JSON-safe bounded scalar for prompt context payloads."""

    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return truncate_prompt_text(value, max_chars=max_chars)
    return truncate_prompt_text(str(value), max_chars=max_chars)


def sanitize_prompt_row(
    row: dict[str, object],
    *,
    max_chars: int = DEFAULT_PROMPT_TEXT_LIMIT,
) -> dict[str, object]:
    """Return a row with bounded cell values for prompt context payloads."""

    return {
        column: sanitize_prompt_value(value, max_chars=max_chars)
        for column, value in row.items()
    }


def sanitize_prompt_rows(
    rows: list[dict[str, object]],
    *,
    max_chars: int = DEFAULT_PROMPT_TEXT_LIMIT,
) -> list[dict[str, object]]:
    """Return rows with bounded cell values for prompt context payloads."""

    return [sanitize_prompt_row(row, max_chars=max_chars) for row in rows]
