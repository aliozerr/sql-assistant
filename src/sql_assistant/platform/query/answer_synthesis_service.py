"""Answer-synthesis prompt building and answer post-processing.

Extracted from query_pipeline_service: renders the answer prompt from a SQL
result and guards the produced answer (row-limit truncation caveat and a
chain-of-thought / meta-commentary leak check).
"""

from __future__ import annotations

import json
from typing import cast

from sql_assistant.platform.query.answer_rendering import (
    DEFAULT_RESPONSE_LANGUAGE,
    render_language_directive,
)
from sql_assistant.platform.query.prompt_context import sanitize_prompt_rows
from sql_assistant.platform.query.prompt_security import harden_system_prompt
from sql_assistant.platform.query.query_execution_service import ReadOnlyQueryExecutionResult
from sql_assistant.prompts import PromptName, render_prompt

ANSWER_SYNTHESIS_SYSTEM_PROMPT = harden_system_prompt(
    "Answer concisely using only the provided SQL result and execution metadata. "
    "Output only the final answer in the user's language. Do not include any "
    "reasoning, planning, step-by-step thinking, English meta-commentary, or "
    "references to row_count/row_limit/metadata field names. Start directly with "
    "the answer."
)
ANSWER_SYNTHESIS_RESULT_ROW_LIMIT = 20

_REASONING_LEAK_MARKERS = (
    "we need",
    "we should",
    "we can",
    "we must",
    "the user asks",
    "the user wants",
    "let me",
    "let's",
    "i need to",
    "i should",
    "i will",
    "i must",
    "need to mention",
    "need mention",
    "row_limit",
    "row_count",
    "finish_reason",
    # Turkish meta-commentary (answers are produced in the user's language). Kept
    # to high-precision phrases that should not appear in a final data answer.
    "kullanıcı soruyor",
    "kullanıcı istiyor",
    "yapmam gerek",
    "yapmamız gerek",
    "hesaplamamız gerek",
    "adım adım",
    "düşünelim",
)


def render_answer_synthesis_prompt(
    *,
    question: str,
    sql: str,
    execution_metadata: dict[str, object],
    response_language: object = DEFAULT_RESPONSE_LANGUAGE,
) -> str:
    """Render the answer synthesis prompt from a SQL result."""

    return render_prompt(
        PromptName.ANSWER_SYNTHESIS,
        {
            "question": question,
            "sql": sql,
            "result_context": serialize_result_context(execution_metadata),
            "execution_context": serialize_execution_context(execution_metadata),
            "response_language_directive": render_language_directive(
                response_language,
                subject="answer",
            ),
        },
    )


def serialize_result_context(execution_metadata: dict[str, object]) -> str:
    """Serialize bounded result rows for answer synthesis."""

    rows = execution_metadata.get("rows", [])
    bounded_rows = rows[:ANSWER_SYNTHESIS_RESULT_ROW_LIMIT] if isinstance(rows, list) else []
    safe_rows = [row for row in bounded_rows if isinstance(row, dict)]
    return json.dumps(
        {
            "columns": execution_metadata.get("columns", []),
            "sample_rows": sanitize_prompt_rows(cast(list[dict[str, object]], safe_rows)),
            "row_count": execution_metadata.get("row_count", 0),
            "sample_row_count": len(safe_rows),
        },
        sort_keys=True,
    )


def serialize_execution_context(execution_metadata: dict[str, object]) -> str:
    """Serialize non-row execution metadata for answer synthesis."""

    return json.dumps(
        {
            "row_count": execution_metadata.get("row_count", 0),
            "row_limit": execution_metadata.get("row_limit"),
            "duration_ms": execution_metadata.get("duration_ms"),
            "timeout_seconds": execution_metadata.get("timeout_seconds"),
            "timeout_enforced": execution_metadata.get("timeout_enforced"),
        },
        sort_keys=True,
    )


def _with_truncation_notice(answer: str, execution: ReadOnlyQueryExecutionResult) -> str:
    """Append a caveat when the result hit the row limit.

    The default deterministic answer path returns the SQL-generation explanation
    verbatim, which can overclaim completeness ("all customers") when the result
    was capped at the row limit. The LLM answer path already gets this guidance
    from the answer-synthesis prompt; this keeps the deterministic path consistent.
    """

    if execution.row_count < execution.row_limit:
        return answer
    notice = (
        f"Note: only the first {execution.row_limit} rows are shown and the result "
        "may not include all matching data, so any extremes are among the shown rows."
    )
    trimmed_answer = answer.strip()
    if not trimmed_answer:
        return notice
    if notice in trimmed_answer:
        return trimmed_answer
    return f"{trimmed_answer}\n\n{notice}"


def _looks_like_reasoning_leak(answer: str) -> bool:
    """Detect chain-of-thought or meta-commentary leaking into the answer text."""

    lowered = answer.lower()
    if any(marker in lowered for marker in _REASONING_LEAK_MARKERS):
        return True
    # A synthesized answer is 1-3 sentences; anything far longer is model rambling.
    return len(answer) > 900
