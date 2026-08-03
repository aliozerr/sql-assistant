from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.json_extraction import extract_json_object_text
from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMChatResult,
    LLMMessage,
    LLMUsageMetadata,
)
from sql_assistant.platform.models import LLMProviderConnection
from sql_assistant.platform.query.prompt_context import sanitize_prompt_rows
from sql_assistant.platform.query.prompt_security import harden_system_prompt
from sql_assistant.prompts import PromptName, render_prompt

ALLOWED_LLM_JUDGE_STATUSES = {"not_run", "passed", "warning", "failed", "error"}
ALLOWED_LLM_JUDGE_ALIGNMENTS = {"passed", "warning", "failed", "not_applicable"}
ALLOWED_LLM_JUDGE_RECOMMENDED_ACTIONS = {
    "allow_review",
    "needs_review",
    "reject_candidate",
}
LLM_JUDGE_SYSTEM_PROMPT = harden_system_prompt("Return only the requested JSON object.")
DEFAULT_LLM_JUDGE_RESULT_ROW_LIMIT = 10
MAX_LLM_JUDGE_ISSUES = 5
MAX_LLM_JUDGE_ISSUE_LENGTH = 180
MAX_LLM_JUDGE_SUMMARY_LENGTH = 280


LLMJudgeChatSender = Callable[
    [LLMProviderConnection, Settings, LLMChatRequest],
    LLMChatResult,
]


@dataclass(frozen=True)
class LLMJudgeResult:
    """Structured, secretless LLM judge metadata."""

    status: str
    score: float
    question_sql_alignment: str
    result_answer_alignment: str
    memory_usage_alignment: str
    issues: list[str] = field(default_factory=list)
    summary: str = ""
    recommended_action: str = "needs_review"
    usage: LLMUsageMetadata | None = None
    provider_error_code: str | None = None


@dataclass(frozen=True)
class LLMJudgeContext:
    """Bounded context rendered into the LLM judge prompt."""

    question: str
    generated_sql: str
    sql_generation_metadata: dict[str, object]
    schema_context: str
    execution_metadata: dict[str, object]
    result_rows: list[dict[str, object]]
    answer: str
    memory_context: str = "none"
    deterministic_context: dict[str, object] = field(default_factory=dict)
    conversation_context: str = "none"


def run_llm_judge(
    *,
    context: LLMJudgeContext,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    allow_result_data: bool = True,
    timeout_seconds: float | None = None,
    send_llm_chat: LLMJudgeChatSender = send_chat_request,
) -> LLMJudgeResult:
    """Run the optional LLM judge without raising provider or parser failures."""

    if not settings.llm_judge_enabled:
        return LLMJudgeResult(
            status="not_run",
            score=0.0,
            question_sql_alignment="not_applicable",
            result_answer_alignment="not_applicable",
            memory_usage_alignment="not_applicable",
            issues=[],
            summary="LLM judge is disabled.",
            recommended_action="needs_review",
        )
    if not allow_result_data:
        return LLMJudgeResult(
            status="not_run",
            score=0.0,
            question_sql_alignment="not_applicable",
            result_answer_alignment="not_applicable",
            memory_usage_alignment="not_applicable",
            issues=[],
            summary="LLM judge skipped because result sharing is disabled.",
            recommended_action="needs_review",
        )
    resolved_timeout_seconds = (
        settings.llm_judge_timeout_seconds
        if timeout_seconds is None
        else timeout_seconds
    )
    if resolved_timeout_seconds <= 0:
        return LLMJudgeResult(
            status="not_run",
            score=0.0,
            question_sql_alignment="not_applicable",
            result_answer_alignment="not_applicable",
            memory_usage_alignment="not_applicable",
            issues=[],
            summary="LLM judge skipped because its pipeline time budget expired.",
            recommended_action="needs_review",
        )

    prompt = render_llm_judge_prompt(
        context,
        result_row_limit=settings.llm_judge_max_result_rows,
    )
    try:
        judge_response = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=[
                    LLMMessage(role="system", content=LLM_JUDGE_SYSTEM_PROMPT),
                    LLMMessage(role="user", content=prompt),
                ],
                temperature=0,
                response_format="json",
                max_tokens=settings.llm_judge_max_tokens,
                timeout_seconds=resolved_timeout_seconds,
            ),
        )
    except LLMClientError as error:
        return _error_result(
            "LLM judge provider request failed.",
            provider_error_code=error.__class__.__name__,
        )

    return replace(parse_llm_judge_response(judge_response.content), usage=judge_response.usage)


def render_llm_judge_prompt(
    context: LLMJudgeContext,
    *,
    result_row_limit: int = DEFAULT_LLM_JUDGE_RESULT_ROW_LIMIT,
) -> str:
    """Render the judge prompt with bounded, secretless context."""

    return render_prompt(
        PromptName.LLM_JUDGE,
        {
            "question": context.question,
            "generated_sql": context.generated_sql,
            "sql_generation_metadata": _json_dump(context.sql_generation_metadata),
            "schema_context": context.schema_context,
            "execution_context": _json_dump(_execution_context(context.execution_metadata)),
            "result_context": _json_dump(
                {
                    "columns": _list_metadata(context.execution_metadata, "columns"),
                    "rows": sanitize_prompt_rows(
                        context.result_rows[: max(result_row_limit, 0)]
                    ),
                    "row_count": context.execution_metadata.get("row_count", 0),
                    "row_limit": context.execution_metadata.get("row_limit"),
                    "sample_row_limit": max(result_row_limit, 0),
                }
            ),
            "answer": context.answer,
            "memory_context": context.memory_context,
            "deterministic_context": _json_dump(context.deterministic_context),
            "conversation_context": context.conversation_context,
        },
    )


def parse_llm_judge_response(response_text: str) -> LLMJudgeResult:
    """Parse an LLM judge JSON response into controlled metadata."""

    try:
        payload = json.loads(extract_json_object_text(response_text))
    except json.JSONDecodeError:
        return _error_result("Judge response was not valid JSON.")

    if not isinstance(payload, dict):
        return _error_result("Judge response was not a JSON object.")

    validation_error = _validate_judge_payload(payload)
    if validation_error is not None:
        return _error_result(validation_error)

    return LLMJudgeResult(
        status=payload["status"],
        score=round(float(payload["score"]), 4),
        question_sql_alignment=payload["question_sql_alignment"],
        result_answer_alignment=payload["result_answer_alignment"],
        memory_usage_alignment=payload["memory_usage_alignment"],
        issues=_bounded_issues(payload["issues"]),
        summary=_bounded_text(payload["summary"].strip(), MAX_LLM_JUDGE_SUMMARY_LENGTH),
        recommended_action=payload["recommended_action"],
    )


def serialize_llm_judge_metadata(result: LLMJudgeResult) -> dict[str, object]:
    """Serialize LLM judge metadata for assistant message storage."""

    return {
        "status": result.status,
        "score": result.score,
        "question_sql_alignment": result.question_sql_alignment,
        "result_answer_alignment": result.result_answer_alignment,
        "memory_usage_alignment": result.memory_usage_alignment,
        "issues": result.issues,
        "summary": result.summary,
        "recommended_action": result.recommended_action,
    }


def _json_dump(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _execution_context(execution_metadata: dict[str, object]) -> dict[str, object]:
    return {
        "columns": _list_metadata(execution_metadata, "columns"),
        "row_count": execution_metadata.get("row_count", 0),
        "row_limit": execution_metadata.get("row_limit"),
        "duration_ms": execution_metadata.get("duration_ms"),
        "timeout_seconds": execution_metadata.get("timeout_seconds"),
        "timeout_enforced": execution_metadata.get("timeout_enforced"),
    }


def _list_metadata(metadata: dict[str, object], key: str) -> list[object]:
    value = metadata.get(key)
    return value if isinstance(value, list) else []


def _validate_judge_payload(payload: dict[str, object]) -> str | None:
    expected_keys = {
        "status",
        "score",
        "question_sql_alignment",
        "result_answer_alignment",
        "memory_usage_alignment",
        "issues",
        "summary",
        "recommended_action",
    }
    payload_keys = set(payload)
    missing_keys = sorted(expected_keys - payload_keys)
    if missing_keys:
        return f"Judge response was missing required fields: {', '.join(missing_keys)}."
    extra_keys = sorted(payload_keys - expected_keys)
    if extra_keys:
        return f"Judge response included unsupported fields: {', '.join(extra_keys)}."

    status = payload["status"]
    if status not in ALLOWED_LLM_JUDGE_STATUSES:
        return "Judge response included an unsupported status."

    score = payload["score"]
    if isinstance(score, bool) or not isinstance(score, int | float):
        return "Judge response score was not a number."
    if not 0 <= float(score) <= 1:
        return "Judge response score was outside the allowed range."

    for key in (
        "question_sql_alignment",
        "result_answer_alignment",
        "memory_usage_alignment",
    ):
        if payload[key] not in ALLOWED_LLM_JUDGE_ALIGNMENTS:
            return f"Judge response included an unsupported {key} value."

    issues = payload["issues"]
    if not isinstance(issues, list) or any(not isinstance(issue, str) for issue in issues):
        return "Judge response issues must be an array of strings."

    summary = payload["summary"]
    if not isinstance(summary, str) or not summary.strip():
        return "Judge response summary must be a non-empty string."

    recommended_action = payload["recommended_action"]
    if recommended_action not in ALLOWED_LLM_JUDGE_RECOMMENDED_ACTIONS:
        return "Judge response included an unsupported recommended action."

    consistency_error = _validate_judge_consistency(
        status=status,
        score=float(score),
        alignments=[
            str(payload["question_sql_alignment"]),
            str(payload["result_answer_alignment"]),
            str(payload["memory_usage_alignment"]),
        ],
        recommended_action=str(recommended_action),
    )
    if consistency_error is not None:
        return consistency_error

    return None


def _validate_judge_consistency(
    *,
    status: object,
    score: float,
    alignments: list[str],
    recommended_action: str,
) -> str | None:
    if status == "passed":
        if score < 0.85:
            return "Judge response passed status requires score >= 0.85."
        if any(alignment not in {"passed", "not_applicable"} for alignment in alignments):
            return "Judge response passed status requires passed applicable alignments."
        if recommended_action == "reject_candidate":
            return "Judge response passed status cannot reject the candidate."
    if status in {"failed", "error"} and recommended_action == "allow_review":
        return "Judge response failed or error status cannot allow normal review."
    if status == "not_run":
        if score != 0:
            return "Judge response not_run status requires score 0."
        if any(alignment != "not_applicable" for alignment in alignments):
            return "Judge response not_run status requires not_applicable alignments."
        if recommended_action != "needs_review":
            return "Judge response not_run status requires needs_review action."
    return None


def _bounded_issues(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    issues = [issue for issue in value if isinstance(issue, str)]
    return [
        _bounded_text(issue.strip(), MAX_LLM_JUDGE_ISSUE_LENGTH)
        for issue in issues[:MAX_LLM_JUDGE_ISSUES]
        if issue.strip()
    ]


def _bounded_text(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    return value[: max_length - 3].rstrip() + "..."


def _error_result(
    summary: str,
    *,
    provider_error_code: str | None = None,
) -> LLMJudgeResult:
    return LLMJudgeResult(
        status="error",
        score=0.0,
        question_sql_alignment="not_applicable",
        result_answer_alignment="not_applicable",
        memory_usage_alignment="not_applicable",
        issues=[summary],
        summary=summary,
        recommended_action="needs_review",
        provider_error_code=provider_error_code,
    )
