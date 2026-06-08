from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import NoReturn

import pytest

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError
from sql_assistant.llm.providers import LLMChatRequest, LLMChatResult, LLMUsageMetadata
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.platform.visualization_service import (
    VisualizationPlannerContext,
    VisualizationResultProfile,
    parse_visualization_planner_response,
    profile_query_result,
    render_visualization_planner_prompt,
    run_visualization_planner,
)


@pytest.fixture(autouse=True)
def isolate_visualization_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep visualization service tests isolated from local planner env."""

    monkeypatch.setenv("VISUALIZATION_PLANNER_ENABLED", "false")
    monkeypatch.setenv("VISUALIZATION_PLANNER_LLM_ENABLED", "false")
    monkeypatch.setenv("VISUALIZATION_PLANNER_MAX_RESULT_ROWS", "5")
    monkeypatch.setenv("VISUALIZATION_PLANNER_MAX_TOKENS", "300")
    monkeypatch.setenv("VISUALIZATION_PLANNER_TIMEOUT_SECONDS", "5")


def test_profile_query_result_builds_bar_contract() -> None:
    profile = profile_query_result(
        columns=["country", "revenue"],
        rows=[
            {"country": "TR", "revenue": 120},
            {"country": "US", "revenue": 90},
            {"country": "DE", "revenue": 70},
        ],
    )

    payload = profile.to_dict()

    assert payload["row_count"] == 3
    assert payload["sample_row_limit"] == 20
    assert payload["sample_rows"] == [
        {"country": "TR", "revenue": 120},
        {"country": "US", "revenue": 90},
        {"country": "DE", "revenue": 70},
    ]
    assert payload["columns"] == [
        {
            "name": "country",
            "inferred_type": "nominal",
            "null_count": 0,
            "distinct_count": 3,
            "sample_values": ["TR", "US", "DE"],
            "numeric_min": None,
            "numeric_max": None,
        },
        {
            "name": "revenue",
            "inferred_type": "quantitative",
            "null_count": 0,
            "distinct_count": 3,
            "sample_values": [120, 90, 70],
            "numeric_min": 70.0,
            "numeric_max": 120.0,
        },
    ]
    assert profile.suggestions[0].chart_type == "bar"
    assert profile.suggestions[0].fields == {"x": "country", "y": "revenue"}


def test_profile_query_result_builds_line_contract_for_temporal_rows() -> None:
    profile = profile_query_result(
        columns=["day", "orders"],
        rows=[
            {"day": date(2026, 6, 1), "orders": 4},
            {"day": date(2026, 6, 2), "orders": 8},
        ],
    )

    assert profile.columns[0].inferred_type == "temporal"
    assert profile.sample_rows == [
        {"day": "2026-06-01", "orders": 4},
        {"day": "2026-06-02", "orders": 8},
    ]
    assert profile.suggestions[0].chart_type == "line"
    assert profile.suggestions[0].fields == {"x": "day", "y": "orders"}


def test_profile_query_result_builds_metric_contract_for_single_kpi_row() -> None:
    profile = profile_query_result(
        columns=["total_revenue", "order_count"],
        rows=[{"total_revenue": 2500.5, "order_count": 12}],
    )

    assert profile.suggestions[0].chart_type == "metric"
    assert profile.suggestions[0].fields == {"values": "total_revenue,order_count"}
    assert profile.suggestions[0].confidence == 0.9


def test_profile_query_result_treats_decimal_values_as_quantitative() -> None:
    profile = profile_query_result(
        columns=["category", "revenue"],
        rows=[
            {"category": "A", "revenue": Decimal("10.25")},
            {"category": "B", "revenue": Decimal("20.50")},
        ],
    )

    assert profile.columns[1].inferred_type == "quantitative"
    assert profile.sample_rows == [
        {"category": "A", "revenue": 10.25},
        {"category": "B", "revenue": 20.5},
    ]


def test_profile_query_result_bounds_rows_columns_and_text() -> None:
    profile = profile_query_result(
        columns=["name", "amount", "extra"],
        rows=[
            {"name": "Very long customer name", "amount": 10, "extra": "ignored"},
            {"name": "Second customer", "amount": 20, "extra": "ignored"},
        ],
        sample_row_limit=1,
        column_limit=2,
        text_limit=8,
    )

    assert profile.row_count == 2
    assert profile.sample_rows == [{"name": "Very ...", "amount": 10}]
    assert profile.warnings == [
        "Profiled first 2 of 3 columns.",
        "Sampled first 1 of 2 rows.",
    ]
    assert [column.name for column in profile.columns] == ["name", "amount"]


def test_profile_query_result_uses_table_fallback_for_empty_results() -> None:
    profile = profile_query_result(columns=["country", "revenue"], rows=[])

    assert profile.columns[0].inferred_type == "unknown"
    assert profile.suggestions == [
        profile.suggestions[0],
    ]
    assert profile.suggestions[0].chart_type == "table"
    assert profile.suggestions[0].confidence == 1.0


def test_render_visualization_planner_prompt_uses_bounded_profile() -> None:
    profile = profile_query_result(
        columns=["country", "revenue"],
        rows=[
            {"country": "TR", "revenue": 120},
            {"country": "US", "revenue": 90},
        ],
        sample_row_limit=1,
    )

    prompt = render_visualization_planner_prompt(
        question="Show revenue by country",
        sql_summary="Grouped revenue by country.",
        profile=profile,
    )

    assert "Show revenue by country" in prompt
    assert "Grouped revenue by country." in prompt
    assert '"sample_row_limit": 1' in prompt
    assert '"country": "TR"' in prompt
    assert '"country": "US"' not in prompt
    assert '"chart_type": "bar"' in prompt
    assert '"allowed_chart_types": ["bar"]' not in prompt
    assert "{result_profile}" not in prompt


def valid_bar_plan_payload() -> dict[str, object]:
    return {
        "status": "chart",
        "chart_type": "bar",
        "confidence": 0.86,
        "title": "Revenue by country",
        "reason": "The profile has a category and a quantitative measure.",
        "encoding": {
            "x": {"field": "country", "type": "nominal"},
            "y": {"field": "revenue", "type": "quantitative"},
        },
        "sort": {"field": "revenue", "direction": "descending"},
        "limits": {"max_categories": 10},
    }


def bar_profile() -> VisualizationResultProfile:
    return profile_query_result(
        columns=["country", "revenue"],
        rows=[
            {"country": "TR", "revenue": 120},
            {"country": "US", "revenue": 90},
        ],
    )


def planner_context() -> VisualizationPlannerContext:
    return VisualizationPlannerContext(
        question="Show revenue by country",
        sql_summary="Grouped revenue by country.",
        columns=["country", "revenue"],
        rows=[
            {"country": "TR", "revenue": 120},
            {"country": "US", "revenue": 90},
        ],
    )


def llm_connection() -> LLMProviderConnection:
    return LLMProviderConnection(
        workspace_id="00000000-0000-0000-0000-000000000001",
        name="Visualization provider",
        provider_type=LLMProviderType.OPENAI,
        encrypted_api_key="encrypted",
        default_model="planner-model",
    )


def test_parse_visualization_planner_response_accepts_valid_chart_spec() -> None:
    plan = parse_visualization_planner_response(
        json.dumps(valid_bar_plan_payload()),
        profile=bar_profile(),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert plan.confidence == 0.86
    assert plan.encoding["x"].field == "country"
    assert plan.encoding["y"].type == "quantitative"
    assert plan.sort is not None
    assert plan.sort.field == "revenue"
    assert plan.to_dict()["fallback_reason"] is None


def test_parse_visualization_planner_response_accepts_fenced_json() -> None:
    response = f"```json\n{json.dumps(valid_bar_plan_payload())}\n```"

    plan = parse_visualization_planner_response(response, profile=bar_profile())

    assert plan.status == "chart"
    assert plan.chart_type == "bar"


def test_parse_visualization_planner_response_rejects_unknown_fields_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["encoding"] = {
        "x": {"field": "country", "type": "nominal"},
        "y": {"field": "profit", "type": "quantitative"},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.chart_type == "table"
    assert plan.fallback_reason == "Planner response referenced an unknown result field."


def test_parse_visualization_response_trusts_model_chart_type() -> None:
    payload = valid_bar_plan_payload()
    payload["chart_type"] = "donut"
    payload["encoding"] = {
        "category": {"field": "COUNTRY", "type": "nominal"},
        "value": {"field": "REVENUE", "type": "quantitative"},
    }
    payload["sort"] = {"field": "REVENUE", "direction": "descending"}

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "chart"
    assert plan.chart_type == "donut"
    assert plan.encoding["category"].field == "country"
    assert plan.encoding["value"].field == "revenue"
    assert plan.sort is not None
    assert plan.sort.field == "revenue"


def test_parse_visualization_response_allows_llm_type_mismatch() -> None:
    profile = profile_query_result(
        columns=["category", "revenue"],
        rows=[
            {"category": "A", "revenue": "10.25"},
            {"category": "B", "revenue": "20.50"},
        ],
    )
    payload = valid_bar_plan_payload()
    payload["encoding"] = {
        "x": {"field": "category", "type": "nominal"},
        "y": {"field": "revenue", "type": "quantitative"},
    }
    payload["sort"] = {"field": "revenue", "direction": "descending"}

    plan = parse_visualization_planner_response(json.dumps(payload), profile=profile)

    assert profile.columns[1].inferred_type == "nominal"
    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert plan.encoding["y"].type == "quantitative"


def test_parse_visualization_planner_response_rejects_executable_payload_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["title"] = "<script>alert('x')</script>"

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response title included unsafe text."


def test_parse_visualization_planner_response_rejects_non_chart_bar_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["status"] = "table_only"

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Non-chart planner responses must use the table chart type."


def test_parse_visualization_planner_response_rejects_chart_table_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["chart_type"] = "table"
    payload["encoding"] = {}
    payload["sort"] = {}
    payload["limits"] = {}

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Chart planner responses must use a renderable chart type."


def test_parse_visualization_planner_response_enforces_prompt_chart_allowlist() -> None:
    payload = valid_bar_plan_payload()

    plan = parse_visualization_planner_response(
        json.dumps(payload),
        profile=bar_profile(),
        allowed_chart_types=["line"],
    )

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Chart planner responses must use a renderable chart type."


def test_parse_visualization_planner_response_rejects_bad_confidence_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["confidence"] = 1.1

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response confidence was outside the allowed range."


def test_parse_visualization_planner_response_rejects_blank_title_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["title"] = "   "

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response title must be a non-empty string."


def test_parse_visualization_planner_response_rejects_bad_sort_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["sort"] = {"field": "revenue", "direction": "sideways"}

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response sort included an unsupported direction."


def test_parse_visualization_planner_response_rejects_bad_limits_safely() -> None:
    payload = valid_bar_plan_payload()
    payload["limits"] = {"max_categories": 99}

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response max_categories was outside the allowed range."


def test_parse_visualization_planner_response_rejects_missing_chart_encoding() -> None:
    payload = valid_bar_plan_payload()
    payload["encoding"] = {
        "x": {"field": "country", "type": "nominal"},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert (
        plan.fallback_reason
        == "Planner response encoding was missing required keys for bar: y."
    )


def test_parse_visualization_planner_response_rejects_bad_series_type() -> None:
    payload = valid_bar_plan_payload()
    payload["encoding"] = {
        "x": {"field": "country", "type": "nominal"},
        "y": {"field": "revenue", "type": "quantitative"},
        "series": {"field": "revenue", "type": "quantitative"},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=bar_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response series encoding must be nominal or boolean."


def test_run_visualization_planner_returns_fallback_when_disabled() -> None:
    calls: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        calls.append(request)
        return LLMChatResult(content=json.dumps(valid_bar_plan_payload()))

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(visualization_planner_enabled=False),
        send_llm_chat=send_chat,
    )

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Visualization planner is disabled."
    assert calls == []


def test_run_visualization_planner_returns_table_when_llm_planner_disabled() -> None:
    calls: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        calls.append(request)
        return LLMChatResult(content=json.dumps(valid_bar_plan_payload()))

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=False,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "table_only"
    assert plan.chart_type == "table"
    assert plan.fallback_reason == "Visualization LLM planner is disabled."
    assert calls == []


def test_run_visualization_planner_calls_provider_and_parses_response() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=json.dumps(valid_bar_plan_payload()),
            usage=LLMUsageMetadata(input_tokens=33, output_tokens=17, total_tokens=50),
        )

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
            visualization_planner_max_result_rows=1,
            visualization_planner_max_tokens=456,
            visualization_planner_timeout_seconds=3,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert len(seen_requests) == 1
    assert seen_requests[0].response_format == "json"
    assert seen_requests[0].max_tokens == 450
    assert seen_requests[0].timeout_seconds == 3
    assert '"sample_row_limit": 1' in seen_requests[0].messages[1].content
    assert '"country": "US"' not in seen_requests[0].messages[1].content
    assert "encrypted" not in seen_requests[0].messages[1].content
    assert plan.usage == LLMUsageMetadata(
        input_tokens=33,
        output_tokens=17,
        total_tokens=50,
    )
    assert "usage" not in plan.to_dict()


def test_run_visualization_planner_retries_without_json_mode() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        if request.response_format == "json":
            raise LLMClientError("json mode unsupported")
        return LLMChatResult(content=json.dumps(valid_bar_plan_payload()))

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert [request.response_format for request in seen_requests] == ["json", None]


def test_parse_visualization_planner_response_extracts_embedded_json() -> None:
    response = f"Here is the chart plan:\n{json.dumps(valid_bar_plan_payload())}\nDone."

    plan = parse_visualization_planner_response(response, profile=bar_profile())

    assert plan.status == "chart"
    assert plan.chart_type == "bar"


def test_run_visualization_planner_caps_provider_profile_rows() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(content=json.dumps(valid_bar_plan_payload()))

    rows = [
        {"country": f"C{index}", "revenue": index}
        for index in range(10)
    ]
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue by country",
            sql_summary="Grouped revenue by country.",
            columns=["country", "revenue"],
            rows=rows,
        ),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
            visualization_planner_max_result_rows=20,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert '"sample_row_limit": 5' in seen_requests[0].messages[1].content
    assert '"country": "C4"' in seen_requests[0].messages[1].content
    assert '"country": "C5"' not in seen_requests[0].messages[1].content


def test_run_visualization_planner_converts_provider_failure_to_fallback() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> NoReturn:
        seen_requests.append(request)
        raise LLMClientError("LLM provider request failed: HTTP 429")

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "table_only"
    assert plan.chart_type == "table"
    assert plan.fallback_reason == "Visualization planner provider rate limit reached."
    assert plan.provider_error_code == "LLMClientError"
    assert [request.response_format for request in seen_requests] == ["json"]


def test_run_visualization_planner_converts_invalid_response_to_fallback() -> None:
    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> LLMChatResult:
        return LLMChatResult(content="not json")

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "table_only"
    assert plan.chart_type == "table"
    assert plan.fallback_reason == "Planner response was not valid JSON."


def test_run_visualization_planner_repairs_invalid_json_once() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        if len(seen_requests) == 1:
            return LLMChatResult(
                content="Here is a plan, but not JSON.",
                usage=LLMUsageMetadata(input_tokens=20, output_tokens=8, total_tokens=28),
            )
        return LLMChatResult(
            content=json.dumps(valid_bar_plan_payload()),
            usage=LLMUsageMetadata(input_tokens=30, output_tokens=12, total_tokens=42),
        )

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert plan.fallback_reason is None
    assert [request.response_format for request in seen_requests] == ["json", "json"]
    assert "Invalid response excerpt" in seen_requests[1].messages[1].content
    assert "Here is a plan, but not JSON." in seen_requests[1].messages[1].content
    assert plan.usage == LLMUsageMetadata(
        input_tokens=50,
        output_tokens=20,
        total_tokens=70,
    )


def test_run_visualization_planner_keeps_fallback_when_repair_is_invalid() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(content="not json")

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "table_only"
    assert plan.chart_type == "table"
    assert plan.fallback_reason == "Planner response was not valid JSON."
    assert [request.response_format for request in seen_requests] == ["json", "json"]
