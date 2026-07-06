from __future__ import annotations

import json
from typing import NoReturn

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError
from sql_assistant.llm.providers import LLMChatRequest, LLMChatResult, LLMUsageMetadata
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.platform.query.followup_suggestion_service import (
    FollowupSuggestionContext,
    parse_followup_suggestions_response,
    render_followup_suggestions_prompt,
    run_followup_suggestions,
    serialize_followup_suggestion_metadata,
    skipped_followup_suggestions,
)


def valid_followup_payload() -> dict[str, object]:
    return {
        "suggestions": [
            "Break this down by month",
            "Show the top 10 only",
            "Compare against last year",
        ]
    }


def followup_context() -> FollowupSuggestionContext:
    return FollowupSuggestionContext(
        question="Show revenue by country",
        sql_summary="Aggregates revenue by country.",
        columns=["country", "revenue"],
        row_count=2,
        row_limit=20,
    )


def llm_connection() -> LLMProviderConnection:
    return LLMProviderConnection(
        workspace_id="00000000-0000-0000-0000-000000000001",
        name="Suggestion provider",
        provider_type=LLMProviderType.OPENAI,
        encrypted_api_key="encrypted",
        default_model="suggest-model",
    )


def test_render_followup_suggestions_prompt_includes_bounded_context() -> None:
    prompt = render_followup_suggestions_prompt(followup_context())

    assert "Show revenue by country" in prompt
    assert "Aggregates revenue by country." in prompt
    assert '"columns": ["country", "revenue"]' in prompt
    assert '"row_count": 2' in prompt
    assert '"row_limit": 20' in prompt
    assert "SAME language" in prompt
    assert "encrypted" not in prompt


def test_render_followup_suggestions_prompt_bounds_and_dedupes_columns() -> None:
    context = FollowupSuggestionContext(
        question="Q",
        sql_summary="S",
        columns=["a", "a"] + [f"col_{index}" for index in range(60)],
        row_count=1,
    )

    prompt = render_followup_suggestions_prompt(context)

    assert prompt.count('"a"') == 1
    assert '"col_38"' in prompt
    assert '"col_39"' not in prompt


def test_run_followup_suggestions_returns_skipped_when_disabled() -> None:
    calls: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        calls.append(request)
        return LLMChatResult(content=json.dumps(valid_followup_payload()))

    result = run_followup_suggestions(
        context=followup_context(),
        llm_connection=llm_connection(),
        settings=Settings(followup_suggestions_llm_enabled=False),
        send_llm_chat=send_chat,
    )

    assert result.status == "skipped"
    assert result.suggestions == []
    assert result.reason == "Follow-up suggestions are disabled."
    assert result.attempted is False
    assert calls == []
    assert serialize_followup_suggestion_metadata(result) == {
        "status": "skipped",
        "suggestions": [],
    }


def test_run_followup_suggestions_calls_provider_and_parses_response() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=json.dumps(valid_followup_payload()),
            usage=LLMUsageMetadata(input_tokens=51, output_tokens=17, total_tokens=68),
        )

    result = run_followup_suggestions(
        context=followup_context(),
        llm_connection=llm_connection(),
        settings=Settings(followup_suggestions_llm_enabled=True),
        send_llm_chat=send_chat,
    )

    assert result.status == "ok"
    assert result.suggestions == [
        "Break this down by month",
        "Show the top 10 only",
        "Compare against last year",
    ]
    assert result.attempted is True
    assert len(seen_requests) == 1
    assert seen_requests[0].response_format == "json"
    assert seen_requests[0].max_tokens == 300
    assert seen_requests[0].timeout_seconds == 20.0
    assert "Show revenue by country" in seen_requests[0].messages[1].content
    assert result.usage == LLMUsageMetadata(
        input_tokens=51,
        output_tokens=17,
        total_tokens=68,
    )


def test_run_followup_suggestions_converts_provider_failure_to_error_metadata() -> None:
    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> NoReturn:
        raise LLMClientError("provider exploded")

    result = run_followup_suggestions(
        context=followup_context(),
        llm_connection=llm_connection(),
        settings=Settings(followup_suggestions_llm_enabled=True),
        send_llm_chat=send_chat,
    )

    assert result.status == "error"
    assert result.suggestions == []
    assert result.reason == "Follow-up suggestion provider request failed."
    assert result.provider_error_code == "LLMClientError"
    assert result.attempted is True
    assert serialize_followup_suggestion_metadata(result) == {
        "status": "error",
        "suggestions": [],
    }


def test_parse_followup_suggestions_response_accepts_valid_json() -> None:
    result = parse_followup_suggestions_response(json.dumps(valid_followup_payload()))

    assert result.status == "ok"
    assert result.suggestions == [
        "Break this down by month",
        "Show the top 10 only",
        "Compare against last year",
    ]


def test_parse_followup_suggestions_response_accepts_fenced_json() -> None:
    response_text = f"```json\n{json.dumps(valid_followup_payload())}\n```"

    result = parse_followup_suggestions_response(response_text)

    assert result.status == "ok"
    assert len(result.suggestions) == 3


def test_parse_followup_suggestions_response_rejects_malformed_json_safely() -> None:
    result = parse_followup_suggestions_response("not json")

    assert result.status == "error"
    assert result.suggestions == []
    assert result.reason == "Follow-up suggestion response was not valid JSON."


def test_parse_followup_suggestions_response_rejects_non_object_payload() -> None:
    result = parse_followup_suggestions_response('["just", "a", "list"]')

    assert result.status == "error"
    assert result.reason == "Follow-up suggestion response was not a JSON object."


def test_parse_followup_suggestions_response_rejects_missing_field() -> None:
    result = parse_followup_suggestions_response('{"questions": ["a", "b"]}')

    assert result.status == "error"
    assert result.reason == (
        "Follow-up suggestion response was missing required fields: suggestions."
    )


def test_parse_followup_suggestions_response_rejects_extra_fields_safely() -> None:
    payload = valid_followup_payload()
    payload["raw_provider_error"] = "secret-ish provider detail"

    result = parse_followup_suggestions_response(json.dumps(payload))

    assert result.status == "error"
    assert result.reason == (
        "Follow-up suggestion response included unsupported fields: raw_provider_error."
    )


def test_parse_followup_suggestions_response_rejects_non_string_entries() -> None:
    result = parse_followup_suggestions_response('{"suggestions": ["a", 2, "b"]}')

    assert result.status == "error"
    assert result.reason == (
        "Follow-up suggestion response suggestions must be an array of strings."
    )


def test_parse_followup_suggestions_response_rejects_empty_array() -> None:
    result = parse_followup_suggestions_response('{"suggestions": []}')

    assert result.status == "error"
    assert result.reason == (
        "Follow-up suggestion response suggestions must be a non-empty array."
    )


def test_parse_followup_suggestions_response_rejects_too_few_usable_suggestions() -> None:
    payload = {"suggestions": ["Break this down by month", "  ", ""]}

    result = parse_followup_suggestions_response(json.dumps(payload))

    assert result.status == "error"
    assert result.reason == (
        "Follow-up suggestion response had too few usable suggestions."
    )


def test_parse_followup_suggestions_response_trims_dedupes_and_caps_at_three() -> None:
    payload = {
        "suggestions": [
            "  Break this down by month  ",
            "break this down by month",
            "Show the top 10 only",
            "Compare against last year",
            "Filter to this quarter",
        ]
    }

    result = parse_followup_suggestions_response(json.dumps(payload))

    assert result.status == "ok"
    assert result.suggestions == [
        "Break this down by month",
        "Show the top 10 only",
        "Compare against last year",
    ]


def test_parse_followup_suggestions_response_bounds_suggestion_length() -> None:
    payload = {
        "suggestions": [
            "x" * 400,
            "Show the top 10 only",
        ]
    }

    result = parse_followup_suggestions_response(json.dumps(payload))

    assert result.status == "ok"
    assert len(result.suggestions[0]) == 160
    assert result.suggestions[0].endswith("...")


def test_parse_followup_suggestions_response_drops_unsafe_suggestions() -> None:
    payload = {
        "suggestions": [
            "<script>alert(1)</script>",
            "Break this down by month",
            "Show the top 10 only",
        ]
    }

    result = parse_followup_suggestions_response(json.dumps(payload))

    assert result.status == "ok"
    assert result.suggestions == [
        "Break this down by month",
        "Show the top 10 only",
    ]


def test_skipped_followup_suggestions_serializes_like_other_optional_stages() -> None:
    result = skipped_followup_suggestions("Answer synthesis failed.")

    assert result.status == "skipped"
    assert result.reason == "Answer synthesis failed."
    assert result.attempted is False
    assert serialize_followup_suggestion_metadata(result) == {
        "status": "skipped",
        "suggestions": [],
    }
