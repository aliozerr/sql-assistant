from __future__ import annotations

import json

from sql_assistant.platform.models import ChatMessage
from sql_assistant.platform.query.prompt_context import truncate_prompt_text

DEFAULT_CONVERSATION_CONTEXT_MESSAGE_LIMIT = 6
CONVERSATION_CONTEXT_CONTENT_LIMIT = 500
CONVERSATION_CONTEXT_SQL_EXPLANATION_LIMIT = 240
# Bounds for the follow-up result preview. Carrying the first few result values
# lets referential follow-ups ("bu filmle ilgili...") resolve which entity was
# discussed instead of the model inventing an identifier.
CONVERSATION_CONTEXT_RESULT_PREVIEW_ROW_LIMIT = 3
CONVERSATION_CONTEXT_RESULT_PREVIEW_CELL_LIMIT = 40
CONVERSATION_CONTEXT_RESULT_PREVIEW_TOTAL_LIMIT = 300


def build_recent_conversation_context(
    messages: list[ChatMessage],
    *,
    max_messages: int = DEFAULT_CONVERSATION_CONTEXT_MESSAGE_LIMIT,
) -> list[dict[str, object]]:
    """Build bounded recent-message context without copying result rows."""

    if max_messages <= 0:
        return []
    recent_messages = messages[-max_messages:]
    return [_serialize_message_context(message) for message in recent_messages]


def serialize_conversation_context(context: list[dict[str, object]]) -> str:
    """Serialize conversation context for prompt rendering."""

    if not context:
        return "none"
    return json.dumps({"recent_messages": context}, sort_keys=True)


def _serialize_message_context(message: ChatMessage) -> dict[str, object]:
    payload: dict[str, object] = {
        "role": message.role.value,
        "content": truncate_prompt_text(
            message.content,
            max_chars=CONVERSATION_CONTEXT_CONTENT_LIMIT,
        ),
    }
    sql_summary = _sql_summary(message.metadata_json)
    if sql_summary:
        payload["sql_summary"] = sql_summary
    return payload


def _sql_summary(metadata: dict[str, object]) -> dict[str, object]:
    sql_generation = metadata.get("sql_generation")
    sql_generation_metadata = sql_generation if isinstance(sql_generation, dict) else {}
    sql_execution = metadata.get("sql_execution")
    summary: dict[str, object] = {
        "sql_hash": sql_generation_metadata.get("sql_hash"),
        "explanation": _bounded_optional_text(
            sql_generation_metadata.get("explanation"),
            max_chars=CONVERSATION_CONTEXT_SQL_EXPLANATION_LIMIT,
        ),
    }
    # Only report result shape when a query actually ran. Otherwise a no-SQL turn
    # (an error message or a clarifying question) would carry a misleading
    # ``row_count: 0`` into the next turn's context.
    if isinstance(sql_execution, dict):
        summary["columns"] = sql_execution.get("columns", [])
        summary["row_count"] = sql_execution.get("row_count", 0)
        summary["result_preview"] = _result_preview(sql_execution.get("rows"))
    return {key: value for key, value in summary.items() if value not in (None, [])}


def _result_preview(rows: object) -> list[dict[str, object]]:
    """Return a bounded preview of the first result rows for follow-up grounding.

    First few rows only, each cell truncated, and a total-size cap so a wide or
    long result cannot bloat the next turn's prompt context.
    """

    if not isinstance(rows, list):
        return []
    preview: list[dict[str, object]] = []
    total_chars = 0
    for row in rows[:CONVERSATION_CONTEXT_RESULT_PREVIEW_ROW_LIMIT]:
        if not isinstance(row, dict):
            continue
        bounded_row: dict[str, object] = {}
        for key, value in row.items():
            cell = _preview_cell(value)
            total_chars += len(str(key)) + len(str(cell))
            if total_chars > CONVERSATION_CONTEXT_RESULT_PREVIEW_TOTAL_LIMIT:
                if bounded_row:
                    preview.append(bounded_row)
                return preview
            bounded_row[str(key)] = cell
        if bounded_row:
            preview.append(bounded_row)
    return preview


def _preview_cell(value: object) -> object:
    if value is None or isinstance(value, bool | int | float):
        return value
    return truncate_prompt_text(
        str(value),
        max_chars=CONVERSATION_CONTEXT_RESULT_PREVIEW_CELL_LIMIT,
    )


def _bounded_optional_text(value: object, *, max_chars: int) -> str | None:
    if not isinstance(value, str):
        return None
    return truncate_prompt_text(value, max_chars=max_chars)
