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
from sql_assistant.platform.query.visualization_service import (
    VisualizationPlannerContext,
    VisualizationResultProfile,
    classify_result_visualization,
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


def test_run_visualization_planner_charts_aggregate_with_id_and_name_label() -> None:
    calls: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        calls.append(request)
        return LLMChatResult(content=json.dumps(valid_bar_plan_payload()))

    context = VisualizationPlannerContext(
        question="Her müşterinin toplam siparişini ve harcamasını göster",
        sql_summary="Per-customer order count and spend.",
        columns=["customerid", "companyname", "totalorders", "totalspend"],
        rows=[
            {"customerid": "BSBEV", "companyname": "B's Beverages", "totalorders": 210,
             "totalspend": 6154115.34},
            {"customerid": "ALFKI", "companyname": "Alfreds", "totalorders": 163,
             "totalspend": 3965464.95},
        ],
    )

    plan = run_visualization_planner(
        context=context,
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=False,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert calls == []


def test_run_visualization_planner_builds_backend_chart_when_llm_planner_disabled() -> None:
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

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert plan.fallback_reason is None
    assert calls == []


def test_run_visualization_planner_builds_backend_bar_without_provider_call() -> None:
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
    assert plan.encoding["x"].field == "country"
    assert plan.encoding["y"].field == "revenue"
    assert plan.response_format is None
    assert plan.usage is None
    assert seen_requests == []
    assert "usage" not in plan.to_dict()


def test_run_visualization_planner_avoids_provider_json_retry_for_backend_chart() -> None:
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
    assert seen_requests == []


def test_run_visualization_planner_avoids_openai_compatible_json_mode_for_backend_chart() -> None:
    seen_requests: list[LLMChatRequest] = []
    connection = LLMProviderConnection(
        workspace_id="00000000-0000-0000-0000-000000000001",
        name="DeepSeek",
        provider_type=LLMProviderType.OPENAI_COMPATIBLE,
        encrypted_api_key="encrypted",
        base_url="https://api.deepseek.example/v1",
        default_model="deepseek-chat",
    )

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(content=json.dumps(valid_bar_plan_payload()))

    plan = run_visualization_planner(
        context=planner_context(),
        llm_connection=connection,
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert seen_requests == []


def test_parse_visualization_planner_response_extracts_embedded_json() -> None:
    response = f"Here is the chart plan:\n{json.dumps(valid_bar_plan_payload())}\nDone."

    plan = parse_visualization_planner_response(response, profile=bar_profile())

    assert plan.status == "chart"
    assert plan.chart_type == "bar"


def test_run_visualization_planner_builds_backend_chart_for_many_rows() -> None:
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
    assert plan.chart_type == "bar"
    assert seen_requests == []


def test_run_visualization_planner_keeps_backend_chart_when_provider_would_fail() -> None:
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

    assert plan.status == "chart"
    assert plan.chart_type == "bar"
    assert plan.fallback_reason is None
    assert plan.provider_error_code is None
    assert seen_requests == []


def test_run_visualization_planner_keeps_detail_results_as_table() -> None:
    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> LLMChatResult:
        raise AssertionError("backend table-only decision should not call the provider")

    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Bu ürünlerin bilgilerini getir",
            sql_summary="Lists product details.",
            columns=["ProductID", "ProductName", "CategoryName", "UnitPrice"],
            rows=[
                {
                    "ProductID": 1,
                    "ProductName": "Chai",
                    "CategoryName": "Beverages",
                    "UnitPrice": 18,
                }
            ],
        ),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
        send_llm_chat=send_chat,
    )

    assert plan.status == "table_only"
    assert plan.chart_type == "table"
    assert plan.reason == "Detail/list-style results should stay as a table."
    assert plan.fallback_reason is None


def test_run_visualization_planner_builds_backend_donut_for_share_question() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue share by country",
            sql_summary="Grouped revenue share by country.",
            columns=["country", "revenue_share"],
            rows=[
                {"country": "TR", "revenue_share": 60},
                {"country": "US", "revenue_share": 40},
            ],
        ),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "donut"
    assert plan.fallback_reason is None


def test_run_visualization_planner_builds_backend_line_for_time_question() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show monthly order count over time",
            sql_summary="Grouped order count by month.",
            columns=["month", "order_count"],
            rows=[
                {"month": "2026-01-01", "order_count": 10},
                {"month": "2026-02-01", "order_count": 12},
            ],
        ),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "line"


def test_run_visualization_planner_builds_backend_histogram_for_distribution_question() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show the distribution of order totals",
            sql_summary="Lists order totals.",
            columns=["order_total"],
            rows=[
                {"order_total": 10},
                {"order_total": 20},
                {"order_total": 30},
            ],
        ),
        llm_connection=llm_connection(),
        settings=Settings(
            visualization_planner_enabled=True,
            visualization_planner_llm_enabled=True,
        ),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "histogram"


def classifier_settings(*, llm_enabled: bool = False) -> Settings:
    return Settings(
        visualization_planner_enabled=True,
        visualization_planner_llm_enabled=llm_enabled,
    )


def test_classifier_picks_line_for_temporal_and_numeric() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Sipariş sayısını aylara göre göster",
            sql_summary="Order count by month.",
            columns=["month", "order_count"],
            rows=[
                {"month": "2026-01-01", "order_count": 10},
                {"month": "2026-02-01", "order_count": 12},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "line"
    assert plan.encoding["x"].field == "month"
    assert plan.encoding["x"].type == "temporal"
    assert plan.encoding["y"].field == "order_count"
    assert plan.selection_source == "deterministic"
    assert plan.to_dict()["selection_source"] == "deterministic"


def test_classifier_picks_area_for_cumulative_measure_over_time() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show the cumulative revenue over time",
            sql_summary="Running revenue total by month.",
            columns=["month", "revenue"],
            rows=[
                {"month": "2026-01-01", "revenue": 100},
                {"month": "2026-02-01", "revenue": 250},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "area"
    assert plan.selection_source == "deterministic"


def test_classifier_picks_area_for_running_total_column_name() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Aylık ciroyu göster",
            sql_summary="Monthly running revenue.",
            columns=["month", "running_revenue"],
            rows=[
                {"month": "2026-01-01", "running_revenue": 100},
                {"month": "2026-02-01", "running_revenue": 250},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.chart_type == "area"


def test_classifier_picks_metric_for_single_row_single_numeric() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Toplam ciro nedir?",
            sql_summary="Total revenue.",
            columns=["total_revenue"],
            rows=[{"total_revenue": 2500.5}],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "metric"
    assert plan.encoding["value"].field == "total_revenue"
    assert plan.selection_source == "deterministic"


def test_classifier_prefers_bar_over_donut_without_share_semantics() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue by category",
            sql_summary="Revenue grouped by category.",
            columns=["category", "revenue"],
            rows=[
                {"category": "A", "revenue": 120},
                {"category": "B", "revenue": 90},
                {"category": "C", "revenue": 60},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.chart_type == "bar"
    assert plan.selection_source == "deterministic"
    assert plan.sort is not None
    assert plan.sort.direction == "descending"


def test_classifier_picks_donut_for_share_column_name() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Kategorilere göre ciro",
            sql_summary="Revenue share by category.",
            columns=["category", "revenue_share"],
            rows=[
                {"category": "A", "revenue_share": 60},
                {"category": "B", "revenue_share": 40},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.chart_type == "donut"
    assert plan.limits == {"max_categories": 6}


def test_classifier_honours_explicit_pie_request() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show the revenue share by category as a pie chart",
            sql_summary="Revenue share by category.",
            columns=["category", "revenue"],
            rows=[
                {"category": "A", "revenue": 60},
                {"category": "B", "revenue": 40},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.chart_type == "pie"


def test_classifier_keeps_many_category_share_as_bar() -> None:
    rows = [{"category": f"C{index}", "revenue": 100 - index} for index in range(8)]
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show the revenue share by category",
            sql_summary="Revenue share by category.",
            columns=["category", "revenue"],
            rows=rows,
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.chart_type == "bar"


def test_classifier_picks_scatter_for_two_numeric_columns() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Is unit price related to quantity sold?",
            sql_summary="Unit price and quantity per order line.",
            columns=["unit_price", "quantity"],
            rows=[
                {"unit_price": 10.5, "quantity": 4},
                {"unit_price": 20.0, "quantity": 2},
                {"unit_price": 7.25, "quantity": 9},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.status == "chart"
    assert plan.chart_type == "scatter"
    assert plan.encoding["x"].field == "unit_price"
    assert plan.encoding["x"].type == "quantitative"
    assert plan.encoding["y"].field == "quantity"
    assert plan.selection_source == "deterministic"


def test_classifier_marks_two_dimension_breakdown_ambiguous() -> None:
    profile = profile_query_result(
        columns=["quarter", "region", "revenue"],
        rows=[
            {"quarter": "Q1", "region": "TR", "revenue": 120},
            {"quarter": "Q1", "region": "US", "revenue": 90},
            {"quarter": "Q2", "region": "TR", "revenue": 140},
            {"quarter": "Q2", "region": "US", "revenue": 110},
        ],
    )

    classification = classify_result_visualization(
        question="Show revenue by quarter and region",
        profile=profile,
    )

    assert classification.decision == "ambiguous"
    assert classification.shortlist == ("grouped_bar", "stacked_bar")
    assert classification.chart_type == "grouped_bar"
    assert classification.confidence == 0.6
    assert classification.encoding["x"].field == "quarter"
    assert classification.encoding["series"].field == "region"


def test_classifier_defaults_breakdown_to_stacked_for_share_intent() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Bölgelere göre çeyreklik ciro payını göster",
            sql_summary="Quarterly revenue share by region.",
            columns=["quarter", "region", "revenue"],
            rows=[
                {"quarter": "Q1", "region": "TR", "revenue": 120},
                {"quarter": "Q1", "region": "US", "revenue": 90},
                {"quarter": "Q2", "region": "TR", "revenue": 140},
                {"quarter": "Q2", "region": "US", "revenue": 110},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.chart_type == "stacked_bar"
    assert plan.selection_source == "deterministic"
    assert plan.selection_reason is not None
    assert "tie-breaker disabled" in plan.selection_reason


def test_llm_tie_breaker_picks_from_shortlist() -> None:
    seen_requests: list[LLMChatRequest] = []

    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=json.dumps({"chart_type": "stacked_bar"}),
            usage=LLMUsageMetadata(input_tokens=10, output_tokens=5, total_tokens=15),
        )

    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue by quarter and region",
            sql_summary="Quarterly revenue by region.",
            columns=["quarter", "region", "revenue"],
            rows=[
                {"quarter": "Q1", "region": "TR", "revenue": 120},
                {"quarter": "Q1", "region": "US", "revenue": 90},
                {"quarter": "Q2", "region": "TR", "revenue": 140},
                {"quarter": "Q2", "region": "US", "revenue": 110},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(llm_enabled=True),
        timeout_seconds=2.5,
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert plan.chart_type == "stacked_bar"
    assert plan.selection_source == "llm"
    assert plan.encoding["x"].field == "quarter"
    assert plan.encoding["series"].field == "region"
    assert len(seen_requests) == 1
    assert seen_requests[0].timeout_seconds is not None
    assert 0 < seen_requests[0].timeout_seconds <= 2.5
    assert '"grouped_bar"' in seen_requests[0].messages[1].content


def test_llm_tie_breaker_skips_provider_when_pipeline_budget_is_exhausted() -> None:
    seen_requests: list[LLMChatRequest] = []

    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue by quarter and region",
            sql_summary="Quarterly revenue by region.",
            columns=["quarter", "region", "revenue"],
            rows=[
                {"quarter": "Q1", "region": "TR", "revenue": 120},
                {"quarter": "Q1", "region": "US", "revenue": 90},
                {"quarter": "Q2", "region": "TR", "revenue": 140},
                {"quarter": "Q2", "region": "US", "revenue": 110},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(llm_enabled=True),
        timeout_seconds=0,
        send_llm_chat=lambda _connection, _settings, request: (
            seen_requests.append(request) or LLMChatResult(content="{}")
        ),
    )

    assert plan.selection_source == "deterministic"
    assert "time budget expired" in (plan.selection_reason or "").lower()
    assert seen_requests == []


def test_llm_tie_breaker_skips_provider_when_result_sharing_is_disabled() -> None:
    seen_requests: list[LLMChatRequest] = []
    context = VisualizationPlannerContext(
        question="Show revenue by quarter and region",
        sql_summary="Quarterly revenue by region.",
        columns=["quarter", "region", "revenue"],
        rows=[
            {"quarter": "Q1", "region": "TR", "revenue": 120},
            {"quarter": "Q1", "region": "US", "revenue": 90},
            {"quarter": "Q2", "region": "TR", "revenue": 140},
            {"quarter": "Q2", "region": "US", "revenue": 110},
        ],
    )

    plan = run_visualization_planner(
        context=context,
        llm_connection=llm_connection(),
        settings=classifier_settings(llm_enabled=True),
        allow_llm_result_data=False,
        send_llm_chat=lambda _connection, _settings, request: (
            seen_requests.append(request) or LLMChatResult(content="{}")
        ),
    )

    assert plan.status == "chart"
    assert plan.selection_source == "deterministic"
    assert "result sharing is disabled" in (plan.selection_reason or "")
    assert seen_requests == []


def test_llm_tie_breaker_failure_keeps_deterministic_default() -> None:
    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> NoReturn:
        raise LLMClientError("LLM provider request failed: HTTP 500")

    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue by quarter and region",
            sql_summary="Quarterly revenue by region.",
            columns=["quarter", "region", "revenue"],
            rows=[
                {"quarter": "Q1", "region": "TR", "revenue": 120},
                {"quarter": "Q1", "region": "US", "revenue": 90},
                {"quarter": "Q2", "region": "TR", "revenue": 140},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(llm_enabled=True),
        send_llm_chat=send_chat,
    )

    assert plan.status == "chart"
    assert plan.chart_type == "grouped_bar"
    assert plan.selection_source == "fallback"


def test_llm_tie_breaker_off_shortlist_answer_keeps_default() -> None:
    def send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> LLMChatResult:
        return LLMChatResult(content=json.dumps({"chart_type": "pie"}))

    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue by quarter and region",
            sql_summary="Quarterly revenue by region.",
            columns=["quarter", "region", "revenue"],
            rows=[
                {"quarter": "Q1", "region": "TR", "revenue": 120},
                {"quarter": "Q1", "region": "US", "revenue": 90},
                {"quarter": "Q2", "region": "TR", "revenue": 140},
            ],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(llm_enabled=True),
        send_llm_chat=send_chat,
    )

    assert plan.chart_type == "grouped_bar"
    assert plan.selection_source == "fallback"
    assert plan.provider_error_code == "contract_validation_failed"


def test_classifier_notes_top_n_for_high_cardinality_category() -> None:
    rows = [{"customer": f"Customer {index}", "revenue": 500 - index} for index in range(30)]
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="En çok ciro getiren müşteriler",
            sql_summary="Revenue per customer.",
            columns=["customer", "revenue"],
            rows=rows,
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.chart_type == "bar"
    assert "top 10" in plan.reason
    assert plan.limits == {"max_categories": 10}


def test_classifier_keeps_extreme_cardinality_as_table() -> None:
    rows = [{"customer": f"Customer {index}", "revenue": 500 - index} for index in range(80)]
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Müşteri başına ciro",
            sql_summary="Revenue per customer.",
            columns=["customer", "revenue"],
            rows=rows,
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(),
    )

    assert plan.status == "table_only"
    assert plan.chart_type == "table"
    assert plan.selection_source == "deterministic"
    assert plan.fallback_reason is None


def test_classifier_keeps_empty_results_as_table() -> None:
    plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question="Show revenue by country",
            sql_summary="Revenue by country.",
            columns=["country", "revenue"],
            rows=[],
        ),
        llm_connection=llm_connection(),
        settings=classifier_settings(llm_enabled=True),
    )

    assert plan.status == "table_only"
    assert plan.reason == "Empty or columnless results should stay as a table."
    assert plan.selection_source == "deterministic"


def test_classifier_collapses_id_and_label_into_one_dimension() -> None:
    profile = profile_query_result(
        columns=["customerid", "companyname", "totalspend"],
        rows=[
            {"customerid": "BSBEV", "companyname": "B's Beverages", "totalspend": 6154115.34},
            {"customerid": "ALFKI", "companyname": "Alfreds", "totalspend": 3965464.95},
        ],
    )

    classification = classify_result_visualization(
        question="Her müşterinin toplam harcamasını göster",
        profile=profile,
    )

    assert classification.decision == "chart"
    assert classification.chart_type == "bar"
    assert classification.encoding["x"].field == "companyname"


def test_classifier_drops_unreadable_series_dimension_to_bar() -> None:
    rows = [
        {"region": f"R{row % 12}", "product": f"P{row % 9}", "revenue": row}
        for row in range(20)
    ]
    profile = profile_query_result(columns=["region", "product", "revenue"], rows=rows)

    classification = classify_result_visualization(
        question="Show revenue by region and product",
        profile=profile,
    )

    assert classification.decision == "chart"
    assert classification.chart_type == "bar"


def scatter_profile() -> VisualizationResultProfile:
    return profile_query_result(
        columns=["unit_price", "quantity"],
        rows=[
            {"unit_price": 10.5, "quantity": 4},
            {"unit_price": 20.0, "quantity": 2},
        ],
    )


def breakdown_profile() -> VisualizationResultProfile:
    return profile_query_result(
        columns=["quarter", "region", "revenue"],
        rows=[
            {"quarter": "Q1", "region": "TR", "revenue": 120},
            {"quarter": "Q1", "region": "US", "revenue": 90},
        ],
    )


def combo_profile() -> VisualizationResultProfile:
    return profile_query_result(
        columns=["category", "revenue", "order_count"],
        rows=[
            {"category": "A", "revenue": 120, "order_count": 12},
            {"category": "B", "revenue": 90, "order_count": 8},
        ],
    )


def test_parse_response_accepts_valid_scatter_spec() -> None:
    payload = {
        "status": "chart",
        "chart_type": "scatter",
        "confidence": 0.7,
        "title": "Quantity vs Unit Price",
        "reason": "Two measures form a correlation.",
        "encoding": {
            "x": {"field": "unit_price", "type": "quantitative"},
            "y": {"field": "quantity", "type": "quantitative"},
        },
        "sort": {},
        "limits": {},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=scatter_profile())

    assert plan.status == "chart"
    assert plan.chart_type == "scatter"
    assert plan.fallback_reason is None


def test_parse_response_rejects_scatter_with_nominal_x() -> None:
    payload = {
        "status": "chart",
        "chart_type": "scatter",
        "confidence": 0.7,
        "title": "Quantity vs Unit Price",
        "reason": "Two measures form a correlation.",
        "encoding": {
            "x": {"field": "unit_price", "type": "nominal"},
            "y": {"field": "quantity", "type": "quantitative"},
        },
        "sort": {},
        "limits": {},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=scatter_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response scatter x encoding must be quantitative."


def test_parse_response_rejects_stacked_bar_without_series() -> None:
    payload = {
        "status": "chart",
        "chart_type": "stacked_bar",
        "confidence": 0.7,
        "title": "Revenue by quarter and region",
        "reason": "Two dimensions and a measure.",
        "encoding": {
            "x": {"field": "quarter", "type": "nominal"},
            "y": {"field": "revenue", "type": "quantitative"},
        },
        "sort": {},
        "limits": {},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=breakdown_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == (
        "Planner response encoding was missing required keys for stacked_bar: series."
    )


def test_parse_response_accepts_valid_grouped_bar_spec() -> None:
    payload = {
        "status": "chart",
        "chart_type": "grouped_bar",
        "confidence": 0.7,
        "title": "Revenue by quarter and region",
        "reason": "Two dimensions and a measure.",
        "encoding": {
            "x": {"field": "quarter", "type": "nominal"},
            "y": {"field": "revenue", "type": "quantitative"},
            "series": {"field": "region", "type": "nominal"},
        },
        "sort": {},
        "limits": {"max_categories": 10},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=breakdown_profile())

    assert plan.status == "chart"
    assert plan.chart_type == "grouped_bar"
    assert plan.encoding["series"].field == "region"


def test_parse_response_rejects_combo_without_second_measure() -> None:
    payload = {
        "status": "chart",
        "chart_type": "combo",
        "confidence": 0.7,
        "title": "Revenue and orders by category",
        "reason": "A bar measure with a line overlay.",
        "encoding": {
            "x": {"field": "category", "type": "nominal"},
            "y": {"field": "revenue", "type": "quantitative"},
        },
        "sort": {},
        "limits": {},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=combo_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == (
        "Planner response encoding was missing required keys for combo: y2."
    )


def test_parse_response_accepts_valid_combo_spec() -> None:
    payload = {
        "status": "chart",
        "chart_type": "combo",
        "confidence": 0.7,
        "title": "Revenue and orders by category",
        "reason": "A bar measure with a line overlay.",
        "encoding": {
            "x": {"field": "category", "type": "nominal"},
            "y": {"field": "revenue", "type": "quantitative"},
            "y2": {"field": "order_count", "type": "quantitative"},
        },
        "sort": {},
        "limits": {},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=combo_profile())

    assert plan.status == "chart"
    assert plan.chart_type == "combo"
    assert plan.encoding["y2"].field == "order_count"
    assert plan.selection_source == "llm"


def test_parse_response_rejects_non_quantitative_second_measure() -> None:
    payload = {
        "status": "chart",
        "chart_type": "combo",
        "confidence": 0.7,
        "title": "Revenue and orders by category",
        "reason": "A bar measure with a line overlay.",
        "encoding": {
            "x": {"field": "category", "type": "nominal"},
            "y": {"field": "revenue", "type": "quantitative"},
            "y2": {"field": "order_count", "type": "nominal"},
        },
        "sort": {},
        "limits": {},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=combo_profile())

    assert plan.status == "table_only"
    assert plan.fallback_reason == "Planner response measure encodings must be quantitative."


def test_parse_response_accepts_valid_area_spec() -> None:
    profile = profile_query_result(
        columns=["month", "revenue"],
        rows=[
            {"month": "2026-01-01", "revenue": 100},
            {"month": "2026-02-01", "revenue": 250},
        ],
    )
    payload = {
        "status": "chart",
        "chart_type": "area",
        "confidence": 0.8,
        "title": "Revenue over time",
        "reason": "Cumulative measure over time.",
        "encoding": {
            "x": {"field": "month", "type": "temporal"},
            "y": {"field": "revenue", "type": "quantitative"},
        },
        "sort": {},
        "limits": {},
    }

    plan = parse_visualization_planner_response(json.dumps(payload), profile=profile)

    assert plan.status == "chart"
    assert plan.chart_type == "area"
