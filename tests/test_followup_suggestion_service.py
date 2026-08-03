from __future__ import annotations

import json
from typing import NoReturn

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError
from sql_assistant.llm.providers import LLMChatRequest, LLMChatResult, LLMUsageMetadata
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.platform.query.followup_suggestion_service import (
    FollowupSchemaTable,
    FollowupSuggestionContext,
    build_followup_schema_tables,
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


def _column(name: str) -> DatabaseColumnMetadata:
    return DatabaseColumnMetadata(name=name, data_type="text", is_nullable=True)


def pagila_schema() -> DatabaseSchemaMetadata:
    return DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="customer",
                columns=[
                    _column("customer_id"),
                    _column("first_name"),
                    _column("last_name"),
                    _column("email"),
                ],
            ),
            DatabaseTableMetadata(
                name="rental",
                columns=[
                    _column("rental_id"),
                    _column("rental_date"),
                    _column("customer_id"),
                ],
            ),
        ]
    )


def customer_schema_tables() -> list[FollowupSchemaTable]:
    return [
        FollowupSchemaTable(
            name="customer",
            columns=["customer_id", "first_name", "last_name", "email"],
        )
    ]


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
        timeout_seconds=4.5,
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
    assert seen_requests[0].timeout_seconds == 4.5
    assert "Show revenue by country" in seen_requests[0].messages[1].content
    assert result.usage == LLMUsageMetadata(
        input_tokens=51,
        output_tokens=17,
        total_tokens=68,
    )


def test_run_followup_suggestions_skips_exhausted_pipeline_budget() -> None:
    calls: list[LLMChatRequest] = []

    result = run_followup_suggestions(
        context=followup_context(),
        llm_connection=llm_connection(),
        settings=Settings(followup_suggestions_llm_enabled=True),
        timeout_seconds=0,
        send_llm_chat=lambda _connection, _settings, request: (
            calls.append(request) or LLMChatResult(content="{}")
        ),
    )

    assert result.status == "skipped"
    assert result.attempted is False
    assert calls == []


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


def test_render_followup_suggestions_prompt_injects_schema_tables_and_columns() -> None:
    context = FollowupSuggestionContext(
        question="List customers",
        sql_summary="Selects customers.",
        columns=["customer_id", "first_name"],
        row_count=5,
        schema_tables=customer_schema_tables(),
    )

    prompt = render_followup_suggestions_prompt(context)

    assert "Available tables and columns" in prompt
    assert "- customer: customer_id, first_name, last_name, email" in prompt
    assert "answerable using ONLY the tables and columns" in prompt


def test_render_followup_suggestions_prompt_marks_schema_unavailable() -> None:
    prompt = render_followup_suggestions_prompt(followup_context())

    assert "schema unavailable" in prompt


def test_build_followup_schema_tables_resolves_touched_tables() -> None:
    tables = build_followup_schema_tables(
        sql="SELECT customer_id, first_name FROM customer",
        schema=pagila_schema(),
        dialect="postgres",
    )

    assert [table.name for table in tables] == ["customer"]
    assert tables[0].columns == ["customer_id", "first_name", "last_name", "email"]


def test_build_followup_schema_tables_returns_empty_without_schema() -> None:
    assert build_followup_schema_tables(
        sql="SELECT 1",
        schema=None,
        dialect="postgres",
    ) == []


def test_build_followup_schema_tables_falls_back_to_full_schema_when_unmatched() -> None:
    tables = build_followup_schema_tables(
        sql="WITH totals AS (SELECT 1 AS n) SELECT n FROM totals",
        schema=pagila_schema(),
        dialect="postgres",
    )

    assert {table.name for table in tables} == {"customer", "rental"}


def multi_schema() -> DatabaseSchemaMetadata:
    return DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="customer",
                schema_name="sales",
                columns=[_column("customer_id"), _column("store_id")],
            ),
            DatabaseTableMetadata(
                name="customer",
                schema_name="person",
                columns=[_column("customer_id"), _column("email")],
            ),
            DatabaseTableMetadata(
                name="rental",
                schema_name="sales",
                columns=[_column("rental_id"), _column("customer_id")],
            ),
        ]
    )


def test_build_followup_schema_tables_grounds_on_the_referenced_schema() -> None:
    tables = build_followup_schema_tables(
        sql="SELECT email FROM person.customer",
        schema=multi_schema(),
        dialect="postgres",
    )

    # Only the schema the statement actually read is grounded, not its
    # same-named sibling in another schema.
    assert [table.name for table in tables] == ["person.customer"]
    assert tables[0].columns == ["customer_id", "email"]


def test_build_followup_schema_tables_resolves_an_unqualified_reference() -> None:
    tables = build_followup_schema_tables(
        sql="SELECT rental_id FROM rental",
        schema=multi_schema(),
        dialect="postgres",
    )

    assert [table.name for table in tables] == ["sales.rental"]


def test_parse_drops_suggestion_with_hallucinated_identifier() -> None:
    payload = {
        "suggestions": [
            "Filter these customers by birth_date",
            "Break this down by first name",
            "Show only customers with a matching last name",
        ]
    }

    result = parse_followup_suggestions_response(
        json.dumps(payload),
        schema_tables=customer_schema_tables(),
        result_columns=["customer_id", "first_name"],
    )

    assert result.status == "ok"
    assert result.suggestions == [
        "Break this down by first name",
        "Show only customers with a matching last name",
    ]
    assert result.filtered_count == 1
    assert serialize_followup_suggestion_metadata(result) == {
        "status": "ok",
        "suggestions": [
            "Break this down by first name",
            "Show only customers with a matching last name",
        ],
        "filtered_count": 1,
    }


def test_parse_keeps_natural_language_suggestions_that_match_no_identifier() -> None:
    payload = {
        "suggestions": [
            "How many customers signed up last month?",
            "Which customers rented the most?",
        ]
    }

    result = parse_followup_suggestions_response(
        json.dumps(payload),
        schema_tables=customer_schema_tables(),
        result_columns=["customer_id"],
    )

    assert result.status == "ok"
    assert result.suggestions == [
        "How many customers signed up last month?",
        "Which customers rented the most?",
    ]
    assert result.filtered_count == 0


def test_parse_keeps_grounded_snake_case_and_camel_case_identifiers() -> None:
    payload = {
        "suggestions": [
            "Group these by customer_id",
            "Sort them by firstName",
        ]
    }

    result = parse_followup_suggestions_response(
        json.dumps(payload),
        schema_tables=customer_schema_tables(),
        result_columns=["customer_id"],
    )

    assert result.status == "ok"
    assert result.suggestions == [
        "Group these by customer_id",
        "Sort them by firstName",
    ]
    assert result.filtered_count == 0


def test_parse_keeps_result_column_alias_not_present_in_base_tables() -> None:
    payload = {
        "suggestions": [
            "Break total_revenue down by month",
            "Compare total_revenue against last year",
        ]
    }

    result = parse_followup_suggestions_response(
        json.dumps(payload),
        schema_tables=customer_schema_tables(),
        result_columns=["total_revenue"],
    )

    assert result.status == "ok"
    assert result.filtered_count == 0


def test_parse_degrades_to_error_when_filter_leaves_too_few_suggestions() -> None:
    payload = {
        "suggestions": [
            "Filter these customers by birth_date",
            "Group them by account_balance",
            "Break this down by first name",
        ]
    }

    result = parse_followup_suggestions_response(
        json.dumps(payload),
        schema_tables=customer_schema_tables(),
        result_columns=["customer_id"],
    )

    assert result.status == "error"
    assert result.suggestions == []
    assert result.reason == (
        "Follow-up suggestions were dropped for referencing tables or columns "
        "absent from the database schema."
    )
    assert result.filtered_count == 2
    assert serialize_followup_suggestion_metadata(result) == {
        "status": "error",
        "suggestions": [],
        "filtered_count": 2,
    }


def test_parse_filter_inactive_without_schema_grounding() -> None:
    payload = {
        "suggestions": [
            "Filter these customers by birth_date",
            "Group them by account_balance",
        ]
    }

    result = parse_followup_suggestions_response(json.dumps(payload))

    assert result.status == "ok"
    assert result.suggestions == [
        "Filter these customers by birth_date",
        "Group them by account_balance",
    ]
    assert result.filtered_count == 0


def test_run_followup_suggestions_filters_against_schema_context() -> None:
    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> LLMChatResult:
        return LLMChatResult(
            content=json.dumps(
                {
                    "suggestions": [
                        "Filter these customers by birth_date",
                        "Break this down by first name",
                        "Rank customers by last name",
                    ]
                }
            )
        )

    context = FollowupSuggestionContext(
        question="List customers",
        sql_summary="Selects customers.",
        columns=["customer_id", "first_name"],
        row_count=5,
        schema_tables=customer_schema_tables(),
    )

    result = run_followup_suggestions(
        context=context,
        llm_connection=llm_connection(),
        settings=Settings(followup_suggestions_llm_enabled=True),
        send_llm_chat=send_chat,
    )

    assert result.status == "ok"
    assert result.filtered_count == 1
    assert "Filter these customers by birth_date" not in result.suggestions
