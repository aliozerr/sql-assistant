"""Optional follow-up question suggestions rendered after a successful answer.

Modeled on the other optional LLM stages (``llm_judge_service``,
``visualization_service``): the suggester is advisory only, is gated behind a
settings flag, and must never fail or slow down the pipeline on a provider or
parsing error — any failure degrades to an ``error``/``skipped`` metadata
object instead of raising.
"""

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
from sql_assistant.prompts import PromptName, render_prompt

ALLOWED_FOLLOWUP_SUGGESTION_STATUSES = {"ok", "skipped", "error"}
FOLLOWUP_SUGGESTION_SYSTEM_PROMPT = (
    "You are a strict JSON follow-up question suggester. Return exactly one JSON object."
)
MIN_FOLLOWUP_SUGGESTIONS = 2
MAX_FOLLOWUP_SUGGESTIONS = 3
MAX_FOLLOWUP_SUGGESTION_LENGTH = 160
MAX_FOLLOWUP_SUGGESTION_COLUMNS = 40


FollowupSuggestionChatSender = Callable[
    [LLMProviderConnection, Settings, LLMChatRequest],
    LLMChatResult,
]


@dataclass(frozen=True)
class FollowupSuggestionContext:
    """Bounded, secretless context used to suggest follow-up questions."""

    question: str
    sql_summary: str
    columns: list[str]
    row_count: int
    row_limit: int | None = None


@dataclass(frozen=True)
class FollowupSuggestionResult:
    """Structured, secretless follow-up suggestion metadata."""

    status: str
    suggestions: list[str] = field(default_factory=list)
    reason: str | None = None
    usage: LLMUsageMetadata | None = None
    provider_error_code: str | None = None
    # True once a provider request was actually sent (success or failure), so
    # callers can decide whether to record a usage event without relying on
    # ``usage`` being present (some providers omit token usage in the response).
    attempted: bool = False


def run_followup_suggestions(
    *,
    context: FollowupSuggestionContext,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    send_llm_chat: FollowupSuggestionChatSender = send_chat_request,
) -> FollowupSuggestionResult:
    """Run the optional follow-up suggester without ever failing the pipeline."""

    if not settings.followup_suggestions_llm_enabled:
        return FollowupSuggestionResult(
            status="skipped",
            reason="Follow-up suggestions are disabled.",
        )

    prompt = render_followup_suggestions_prompt(context)
    try:
        response = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=[
                    LLMMessage(role="system", content=FOLLOWUP_SUGGESTION_SYSTEM_PROMPT),
                    LLMMessage(role="user", content=prompt),
                ],
                temperature=0,
                response_format="json",
                max_tokens=settings.followup_suggestions_max_tokens,
                timeout_seconds=settings.followup_suggestions_timeout_seconds,
                seed=settings.llm_request_seed,
                top_p=settings.llm_request_top_p,
            ),
        )
    except LLMClientError as error:
        return replace(
            _error_result(
                "Follow-up suggestion provider request failed.",
                provider_error_code=error.__class__.__name__,
            ),
            attempted=True,
        )

    return replace(
        parse_followup_suggestions_response(response.content),
        usage=response.usage,
        attempted=True,
    )


def skipped_followup_suggestions(reason: str) -> FollowupSuggestionResult:
    """Build skipped follow-up suggestion metadata for pipeline paths that skip it.

    Used when an earlier pipeline stage already failed (e.g. answer synthesis),
    so no additional provider call is worth making.
    """

    return FollowupSuggestionResult(status="skipped", reason=reason)


def render_followup_suggestions_prompt(context: FollowupSuggestionContext) -> str:
    """Render the follow-up suggestion prompt with bounded, secretless context."""

    return render_prompt(
        PromptName.FOLLOWUP_SUGGESTIONS,
        {
            "question": context.question,
            "sql_summary": context.sql_summary,
            "result_profile": _json_dump(
                {
                    "columns": _bounded_columns(context.columns),
                    "row_count": context.row_count,
                    "row_limit": context.row_limit,
                }
            ),
        },
    )


def parse_followup_suggestions_response(response_text: str) -> FollowupSuggestionResult:
    """Parse and validate a follow-up suggestion JSON response."""

    try:
        payload = json.loads(extract_json_object_text(response_text))
    except json.JSONDecodeError:
        return _error_result("Follow-up suggestion response was not valid JSON.")

    if not isinstance(payload, dict):
        return _error_result("Follow-up suggestion response was not a JSON object.")

    validation_error = _validate_followup_payload(payload)
    if validation_error is not None:
        return _error_result(validation_error)

    suggestions = _normalize_suggestions(payload["suggestions"])
    if len(suggestions) < MIN_FOLLOWUP_SUGGESTIONS:
        return _error_result(
            "Follow-up suggestion response had too few usable suggestions."
        )

    return FollowupSuggestionResult(status="ok", suggestions=suggestions)


def serialize_followup_suggestion_metadata(
    result: FollowupSuggestionResult,
) -> dict[str, object]:
    """Serialize follow-up suggestion metadata for assistant message storage."""

    return {
        "status": result.status,
        "suggestions": result.suggestions,
    }


def _validate_followup_payload(payload: dict[str, object]) -> str | None:
    expected_keys = {"suggestions"}
    payload_keys = set(payload)
    missing_keys = sorted(expected_keys - payload_keys)
    if missing_keys:
        return (
            "Follow-up suggestion response was missing required fields: "
            f"{', '.join(missing_keys)}."
        )
    extra_keys = sorted(payload_keys - expected_keys)
    if extra_keys:
        return (
            "Follow-up suggestion response included unsupported fields: "
            f"{', '.join(extra_keys)}."
        )

    suggestions = payload["suggestions"]
    if not isinstance(suggestions, list) or not suggestions:
        return "Follow-up suggestion response suggestions must be a non-empty array."
    if any(not isinstance(item, str) for item in suggestions):
        return "Follow-up suggestion response suggestions must be an array of strings."

    return None


def _normalize_suggestions(value: object) -> list[str]:
    """Trim, drop unsafe/duplicate entries, and cap suggestions at 3."""

    if not isinstance(value, list):
        return []
    normalized: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        trimmed = _bounded_text(item.strip(), MAX_FOLLOWUP_SUGGESTION_LENGTH)
        if not trimmed or _contains_unsafe_text(trimmed):
            continue
        dedupe_key = trimmed.casefold()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        normalized.append(trimmed)
        if len(normalized) >= MAX_FOLLOWUP_SUGGESTIONS:
            break
    return normalized


def _bounded_columns(columns: list[str]) -> list[str]:
    seen_columns: set[str] = set()
    bounded_columns: list[str] = []
    for raw_column in columns:
        column = str(raw_column)
        if column in seen_columns:
            continue
        seen_columns.add(column)
        bounded_columns.append(column)
        if len(bounded_columns) >= MAX_FOLLOWUP_SUGGESTION_COLUMNS:
            break
    return bounded_columns


def _json_dump(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _bounded_text(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    return value[: max(max_length - 3, 0)].rstrip() + "..."


def _contains_unsafe_text(value: str) -> bool:
    lowered_value = value.lower()
    unsafe_patterns = (
        "<script",
        "</script",
        "javascript:",
        "function(",
        "=>",
        "document.",
        "window.",
        "<iframe",
        "<svg",
    )
    return any(pattern in lowered_value for pattern in unsafe_patterns)


def _error_result(
    summary: str,
    *,
    provider_error_code: str | None = None,
) -> FollowupSuggestionResult:
    return FollowupSuggestionResult(
        status="error",
        suggestions=[],
        reason=summary,
        provider_error_code=provider_error_code,
    )
