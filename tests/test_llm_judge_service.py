from __future__ import annotations

import json
from dataclasses import replace
from typing import NoReturn

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError
from sql_assistant.llm.providers import LLMChatRequest, LLMChatResult, LLMUsageMetadata
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.platform.query.llm_judge_service import (
    LLMJudgeContext,
    parse_llm_judge_response,
    render_llm_judge_prompt,
    run_llm_judge,
    serialize_llm_judge_metadata,
)


def valid_judge_payload() -> dict[str, object]:
    return {
        "status": "passed",
        "score": 0.88,
        "question_sql_alignment": "passed",
        "result_answer_alignment": "passed",
        "memory_usage_alignment": "passed",
        "issues": [],
        "summary": "The SQL and answer are grounded in the result.",
        "recommended_action": "allow_review",
    }


def judge_context() -> LLMJudgeContext:
    return LLMJudgeContext(
        question="Show top customers",
        generated_sql="SELECT customer, total FROM customers ORDER BY total DESC LIMIT 10",
        sql_generation_metadata={"confidence": 0.91, "explanation": "Uses customers."},
        schema_context='{"tables": [{"name": "customers"}]}',
        execution_metadata={
            "columns": ["customer", "total"],
            "row_count": 3,
            "row_limit": 100,
            "duration_ms": 12,
            "timeout_seconds": 10,
            "timeout_enforced": True,
        },
        result_rows=[
            {"customer": "Acme", "total": 42},
            {"customer": "Beta", "total": 20},
            {"customer": "Gamma", "total": 10},
        ],
        answer="Acme is the top customer with 42.",
        memory_context="none",
        deterministic_context={"quality_judge": {"status": "passed"}},
        conversation_context="none",
    )


def llm_connection() -> LLMProviderConnection:
    return LLMProviderConnection(
        workspace_id="00000000-0000-0000-0000-000000000001",
        name="Judge provider",
        provider_type=LLMProviderType.OPENAI,
        encrypted_api_key="encrypted",
        default_model="judge-model",
    )


def test_render_llm_judge_prompt_bounds_result_rows() -> None:
    prompt = render_llm_judge_prompt(judge_context(), result_row_limit=1)

    assert '"sample_row_limit": 1' in prompt
    assert '"customer": "Acme"' in prompt
    assert '"customer": "Beta"' not in prompt
    assert "encrypted" not in prompt


def test_render_llm_judge_prompt_truncates_large_result_cells() -> None:
    context = replace(
        judge_context(),
        result_rows=[{"customer": "x" * 400, "total": 42}],
    )

    prompt = render_llm_judge_prompt(context, result_row_limit=1)

    assert f'"customer": "{"x" * 237}..."' in prompt
    assert "x" * 260 not in prompt


def test_run_llm_judge_returns_not_run_when_disabled() -> None:
    calls: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        calls.append(request)
        return LLMChatResult(content=json.dumps(valid_judge_payload()))

    result = run_llm_judge(
        context=judge_context(),
        llm_connection=llm_connection(),
        settings=Settings(llm_judge_enabled=False),
        send_llm_chat=send_chat,
    )

    assert result.status == "not_run"
    assert result.summary == "LLM judge is disabled."
    assert calls == []


def test_run_llm_judge_calls_provider_and_parses_response() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=json.dumps(valid_judge_payload()),
            usage=LLMUsageMetadata(input_tokens=41, output_tokens=19, total_tokens=60),
        )

    result = run_llm_judge(
        context=judge_context(),
        llm_connection=llm_connection(),
        settings=Settings(llm_judge_enabled=True, llm_judge_max_result_rows=1),
        send_llm_chat=send_chat,
    )

    assert result.status == "passed"
    assert result.score == 0.88
    assert len(seen_requests) == 1
    assert seen_requests[0].response_format == "json"
    assert seen_requests[0].max_tokens == 700
    assert seen_requests[0].timeout_seconds == 20.0
    assert '"sample_row_limit": 1' in seen_requests[0].messages[1].content
    assert result.usage == LLMUsageMetadata(
        input_tokens=41,
        output_tokens=19,
        total_tokens=60,
    )


def test_run_llm_judge_skips_provider_when_result_sharing_is_disabled() -> None:
    calls: list[LLMChatRequest] = []

    result = run_llm_judge(
        context=judge_context(),
        llm_connection=llm_connection(),
        settings=Settings(llm_judge_enabled=True),
        allow_result_data=False,
        send_llm_chat=lambda _connection, _settings, request: (
            calls.append(request) or LLMChatResult(content="{}")
        ),
    )

    assert result.status == "not_run"
    assert result.summary == "LLM judge skipped because result sharing is disabled."
    assert calls == []


def test_run_llm_judge_skips_provider_when_pipeline_budget_is_exhausted() -> None:
    calls: list[LLMChatRequest] = []

    result = run_llm_judge(
        context=judge_context(),
        llm_connection=llm_connection(),
        settings=Settings(llm_judge_enabled=True),
        timeout_seconds=0,
        send_llm_chat=lambda _connection, _settings, request: (
            calls.append(request) or LLMChatResult(content="{}")
        ),
    )

    assert result.status == "not_run"
    assert "time budget expired" in result.summary
    assert calls == []


def test_run_llm_judge_converts_provider_failure_to_error_metadata() -> None:
    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> NoReturn:
        raise LLMClientError("provider exploded")

    result = run_llm_judge(
        context=judge_context(),
        llm_connection=llm_connection(),
        settings=Settings(llm_judge_enabled=True),
        send_llm_chat=send_chat,
    )

    assert serialize_llm_judge_metadata(result) == {
        "status": "error",
        "score": 0.0,
        "question_sql_alignment": "not_applicable",
        "result_answer_alignment": "not_applicable",
        "memory_usage_alignment": "not_applicable",
        "issues": ["LLM judge provider request failed."],
        "summary": "LLM judge provider request failed.",
        "recommended_action": "needs_review",
    }
    assert result.provider_error_code == "LLMClientError"


def test_parse_llm_judge_response_accepts_valid_json() -> None:
    result = parse_llm_judge_response(json.dumps(valid_judge_payload()))

    assert serialize_llm_judge_metadata(result) == valid_judge_payload()


def test_parse_llm_judge_response_accepts_fenced_json() -> None:
    response_text = f"```json\n{json.dumps(valid_judge_payload())}\n```"

    result = parse_llm_judge_response(response_text)

    assert result.status == "passed"
    assert result.score == 0.88
    assert result.recommended_action == "allow_review"


def test_parse_llm_judge_response_rejects_unknown_status_safely() -> None:
    payload = valid_judge_payload()
    payload["status"] = "approved"

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.score == 0.0
    assert result.question_sql_alignment == "not_applicable"
    assert result.recommended_action == "needs_review"
    assert result.issues == ["Judge response included an unsupported status."]


def test_parse_llm_judge_response_rejects_unknown_recommended_action_safely() -> None:
    payload = valid_judge_payload()
    payload["recommended_action"] = "approve_candidate"

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == ["Judge response included an unsupported recommended action."]


def test_parse_llm_judge_response_rejects_missing_score_safely() -> None:
    payload = valid_judge_payload()
    del payload["score"]

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == ["Judge response was missing required fields: score."]


def test_parse_llm_judge_response_rejects_malformed_json_safely() -> None:
    result = parse_llm_judge_response("not json")

    assert serialize_llm_judge_metadata(result) == {
        "status": "error",
        "score": 0.0,
        "question_sql_alignment": "not_applicable",
        "result_answer_alignment": "not_applicable",
        "memory_usage_alignment": "not_applicable",
        "issues": ["Judge response was not valid JSON."],
        "summary": "Judge response was not valid JSON.",
        "recommended_action": "needs_review",
    }


def test_parse_llm_judge_response_rejects_out_of_range_score_safely() -> None:
    payload = valid_judge_payload()
    payload["score"] = 1.1

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == ["Judge response score was outside the allowed range."]


def test_parse_llm_judge_response_rejects_extra_fields_safely() -> None:
    payload = valid_judge_payload()
    payload["raw_provider_error"] = "secret-ish provider detail"

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == [
        "Judge response included unsupported fields: raw_provider_error."
    ]


def test_parse_llm_judge_response_rejects_passed_status_with_low_score() -> None:
    payload = valid_judge_payload()
    payload["score"] = 0.72

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == ["Judge response passed status requires score >= 0.85."]


def test_parse_llm_judge_response_rejects_passed_status_with_failed_alignment() -> None:
    payload = valid_judge_payload()
    payload["result_answer_alignment"] = "failed"

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == [
        "Judge response passed status requires passed applicable alignments."
    ]


def test_parse_llm_judge_response_rejects_passed_status_with_reject_action() -> None:
    payload = valid_judge_payload()
    payload["recommended_action"] = "reject_candidate"

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == [
        "Judge response passed status cannot reject the candidate."
    ]


def test_parse_llm_judge_response_rejects_failed_status_with_allow_review() -> None:
    payload = valid_judge_payload()
    payload["status"] = "failed"
    payload["score"] = 0.3
    payload["question_sql_alignment"] = "failed"
    payload["recommended_action"] = "allow_review"

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == [
        "Judge response failed or error status cannot allow normal review."
    ]


def test_parse_llm_judge_response_rejects_inconsistent_not_run_status() -> None:
    payload = valid_judge_payload()
    payload["status"] = "not_run"

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "error"
    assert result.issues == ["Judge response not_run status requires score 0."]


def test_parse_llm_judge_response_bounds_summary_and_issues() -> None:
    payload = valid_judge_payload()
    payload["status"] = "warning"
    payload["score"] = 0.7
    payload["result_answer_alignment"] = "warning"
    payload["recommended_action"] = "needs_review"
    payload["summary"] = "x" * 400
    payload["issues"] = [f"{index}-" + ("y" * 240) for index in range(8)]

    result = parse_llm_judge_response(json.dumps(payload))

    assert result.status == "warning"
    assert len(result.summary) == 280
    assert result.summary.endswith("...")
    assert len(result.issues) == 5
    assert all(len(issue) <= 180 for issue in result.issues)
    assert all(issue.endswith("...") for issue in result.issues)
