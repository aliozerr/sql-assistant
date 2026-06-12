from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from math import isfinite
from typing import Literal

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMChatResult,
    LLMMessage,
    LLMUsageMetadata,
)
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.prompts import PromptName, render_prompt

VisualizationColumnType = Literal["quantitative", "temporal", "nominal", "boolean", "unknown"]
VisualizationSuggestionType = Literal["table", "metric", "bar", "line", "pie", "donut", "histogram"]
VisualizationPlannerStatus = Literal["chart", "table_only", "not_applicable", "error"]
VisualizationSortDirection = Literal["ascending", "descending"]
VisualizationCellValue = str | int | float | bool | None

ALLOWED_VISUALIZATION_STATUSES = {"chart", "table_only", "not_applicable", "error"}
ALLOWED_VISUALIZATION_CHART_TYPES = {"metric", "bar", "line", "pie", "donut", "histogram"}
TABLE_VISUALIZATION_CHART_TYPE = "table"
ALLOWED_VISUALIZATION_ENCODING_KEYS = {"x", "y", "series", "category", "value"}
ALLOWED_VISUALIZATION_ENCODING_TYPES = {"nominal", "quantitative", "temporal", "boolean"}
ALLOWED_VISUALIZATION_SORT_DIRECTIONS = {"ascending", "descending"}
MAX_VISUALIZATION_TITLE_LENGTH = 120
MAX_VISUALIZATION_REASON_LENGTH = 240
DEFAULT_VISUALIZATION_SAMPLE_ROW_LIMIT = 20
MAX_VISUALIZATION_PLANNER_SAMPLE_ROWS = 5
DEFAULT_VISUALIZATION_COLUMN_LIMIT = 12
DEFAULT_VISUALIZATION_TEXT_LIMIT = 120
DEFAULT_VISUALIZATION_CATEGORY_LIMIT = 10
MAX_VISUALIZATION_PLANNER_RESPONSE_TOKENS = 450
NON_RETRYABLE_VISUALIZATION_PROVIDER_ERRORS = ("HTTP 401", "HTTP 403", "HTTP 429")
DETAIL_INTENT_TERMS = (
    "bilgilerini getir",
    "bilgileri",
    "detay",
    "detayları",
    "listele",
    "list",
    "show information",
    "get information",
    "details",
)
DETAIL_FIELD_TERMS = (
    "id",
    "name",
    "first",
    "last",
    "email",
    "phone",
    "address",
    "title",
    "description",
    "contact",
    "city",
    "country",
    "postal",
)
SHARE_INTENT_TERMS = ("share", "percentage", "percent", "oran", "pay", "yüzde")
RANKING_INTENT_TERMS = (
    "top",
    "highest",
    "most",
    "least",
    "ranking",
    "sırala",
    "en çok",
    "en fazla",
    "en yüksek",
)
TREND_INTENT_TERMS = ("trend", "over time", "monthly", "daily", "yearly", "aylara", "yıllara")
HISTOGRAM_INTENT_TERMS = ("distribution", "histogram", "dağılım")
DEFAULT_ALLOWED_VISUALIZATION_CHART_TYPES = [
    "metric",
    "bar",
    "line",
    "pie",
    "donut",
    "histogram",
]
VISUALIZATION_PLANNER_SYSTEM_PROMPT = (
    "You are a strict JSON visualization planner. Return exactly one JSON object."
)
VISUALIZATION_PLANNER_REPAIR_SYSTEM_PROMPT = (
    "You repair visualization planner output. Return exactly one valid JSON object."
)
VISUALIZATION_PLANNER_INVALID_JSON_FALLBACK = "Planner response was not valid JSON."
MAX_VISUALIZATION_REPAIR_RESPONSE_LENGTH = 2000

VisualizationPlannerChatSender = Callable[
    [LLMProviderConnection, Settings, LLMChatRequest],
    LLMChatResult,
]


@dataclass(frozen=True)
class VisualizationColumnProfile:
    """Deterministic profile for one query result column."""

    name: str
    inferred_type: VisualizationColumnType
    null_count: int
    distinct_count: int
    sample_values: list[VisualizationCellValue] = field(default_factory=list)
    numeric_min: float | None = None
    numeric_max: float | None = None


@dataclass(frozen=True)
class VisualizationSuggestion:
    """Deterministic chart candidate derived from a result profile."""

    chart_type: VisualizationSuggestionType
    confidence: float
    reason: str
    fields: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class VisualizationResultProfile:
    """Stable, JSON-safe planner input for bounded query results."""

    row_count: int
    sample_row_limit: int
    columns: list[VisualizationColumnProfile]
    sample_rows: list[dict[str, VisualizationCellValue]]
    suggestions: list[VisualizationSuggestion]
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        """Serialize the profile into the strict planner contract."""

        return {
            "row_count": self.row_count,
            "sample_row_limit": self.sample_row_limit,
            "columns": [
                {
                    "name": column.name,
                    "inferred_type": column.inferred_type,
                    "null_count": column.null_count,
                    "distinct_count": column.distinct_count,
                    "sample_values": column.sample_values,
                    "numeric_min": column.numeric_min,
                    "numeric_max": column.numeric_max,
                }
                for column in self.columns
            ],
            "sample_rows": self.sample_rows,
            "suggestions": [
                {
                    "chart_type": suggestion.chart_type,
                    "confidence": suggestion.confidence,
                    "reason": suggestion.reason,
                    "fields": suggestion.fields,
                }
                for suggestion in self.suggestions
            ],
            "warnings": self.warnings,
        }


@dataclass(frozen=True)
class VisualizationEncodingField:
    """Validated chart encoding field."""

    field: str
    type: VisualizationColumnType

    def to_dict(self) -> dict[str, str]:
        """Serialize an encoding field for frontend chart rendering."""

        return {"field": self.field, "type": self.type}


@dataclass(frozen=True)
class VisualizationSort:
    """Validated chart sort instruction."""

    field: str
    direction: VisualizationSortDirection

    def to_dict(self) -> dict[str, str]:
        """Serialize a sort instruction for frontend chart rendering."""

        return {"field": self.field, "direction": self.direction}


@dataclass(frozen=True)
class VisualizationPlan:
    """Backend-validated visualization planner decision."""

    status: VisualizationPlannerStatus
    chart_type: VisualizationSuggestionType
    confidence: float
    title: str
    reason: str
    encoding: dict[str, VisualizationEncodingField] = field(default_factory=dict)
    sort: VisualizationSort | None = None
    limits: dict[str, int] = field(default_factory=dict)
    validation_warnings: list[str] = field(default_factory=list)
    fallback_reason: str | None = None
    usage: LLMUsageMetadata | None = None
    provider_error_code: str | None = None
    response_format: str | None = None

    def to_dict(self) -> dict[str, object]:
        """Serialize the validated plan for assistant metadata and UI use."""

        return {
            "status": self.status,
            "chart_type": self.chart_type,
            "confidence": self.confidence,
            "title": self.title,
            "reason": self.reason,
            "encoding": {
                key: value.to_dict()
                for key, value in sorted(self.encoding.items())
            },
            "sort": self.sort.to_dict() if self.sort is not None else None,
            "limits": self.limits,
            "validation_warnings": self.validation_warnings,
            "fallback_reason": self.fallback_reason,
            "provider_error_code": self.provider_error_code,
            "response_format": self.response_format,
        }


@dataclass(frozen=True)
class VisualizationPlannerContext:
    """Bounded query result context used for visualization planning."""

    question: str
    sql_summary: str
    columns: list[str]
    rows: list[dict[str, object]]


@dataclass(frozen=True)
class VisualizationPlannerProviderResponse:
    """Provider response plus the request format that produced it."""

    result: LLMChatResult
    response_format: str | None


def profile_query_result(
    *,
    columns: list[str],
    rows: list[dict[str, object]],
    sample_row_limit: int = DEFAULT_VISUALIZATION_SAMPLE_ROW_LIMIT,
    column_limit: int = DEFAULT_VISUALIZATION_COLUMN_LIMIT,
    text_limit: int = DEFAULT_VISUALIZATION_TEXT_LIMIT,
    category_limit: int = DEFAULT_VISUALIZATION_CATEGORY_LIMIT,
) -> VisualizationResultProfile:
    """Build a deterministic, bounded visualization profile for query results."""

    normalized_columns = _bounded_columns(columns, column_limit=column_limit)
    warnings: list[str] = []
    if len(columns) > len(normalized_columns):
        warnings.append(f"Profiled first {len(normalized_columns)} of {len(columns)} columns.")

    bounded_row_limit = max(sample_row_limit, 0)
    normalized_rows = [
        _normalize_row(row, normalized_columns, text_limit=text_limit)
        for row in rows[:bounded_row_limit]
    ]
    if len(rows) > len(normalized_rows):
        warnings.append(f"Sampled first {len(normalized_rows)} of {len(rows)} rows.")

    column_profiles = [
        _profile_column(column, normalized_rows, category_limit=category_limit)
        for column in normalized_columns
    ]
    suggestions = _build_suggestions(column_profiles, row_count=len(rows))
    if not suggestions:
        suggestions = [
            VisualizationSuggestion(
                chart_type="table",
                confidence=1.0,
                reason="Table fallback is safest for this result shape.",
            )
        ]

    return VisualizationResultProfile(
        row_count=len(rows),
        sample_row_limit=bounded_row_limit,
        columns=column_profiles,
        sample_rows=normalized_rows,
        suggestions=suggestions,
        warnings=warnings,
    )


def run_visualization_planner(
    *,
    context: VisualizationPlannerContext,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    send_llm_chat: VisualizationPlannerChatSender = send_chat_request,
) -> VisualizationPlan:
    """Run the optional visualization planner with safe table fallback."""

    profile = profile_query_result(
        columns=context.columns,
        rows=context.rows,
        sample_row_limit=min(
            settings.visualization_planner_max_result_rows,
            MAX_VISUALIZATION_PLANNER_SAMPLE_ROWS,
        ),
    )
    if not settings.visualization_planner_enabled:
        return _fallback_plan("Visualization planner is disabled.")

    backend_plan = _build_backend_visualization_plan(
        question=context.question,
        profile=profile,
    )
    if backend_plan is not None:
        return backend_plan

    if not settings.visualization_planner_llm_enabled:
        return _table_only_plan("Visualization LLM planner is disabled.")

    allowed_chart_types = DEFAULT_ALLOWED_VISUALIZATION_CHART_TYPES
    prompt = render_visualization_planner_prompt(
        question=context.question,
        sql_summary=context.sql_summary,
        profile=profile,
        allowed_chart_types=allowed_chart_types,
    )
    try:
        planner_provider_response = _send_visualization_planner_request(
            llm_connection=llm_connection,
            settings=settings,
            prompt=prompt,
            send_llm_chat=send_llm_chat,
        )
    except LLMClientError as error:
        return _fallback_plan(
            _visualization_provider_error_reason(error),
            provider_error_code=_visualization_provider_error_code(error),
        )
    if planner_provider_response is None:
        return _fallback_plan("Visualization planner provider request failed.")

    planner_response = planner_provider_response.result
    planner_response_format = planner_provider_response.response_format
    plan = parse_visualization_planner_response(
        planner_response.content,
        profile=profile,
        allowed_chart_types=allowed_chart_types,
    )
    if plan.fallback_reason is None:
        return replace(
            plan,
            usage=planner_response.usage,
            response_format=planner_response_format,
        )

    try:
        repaired_response = _send_visualization_planner_repair_request(
            llm_connection=llm_connection,
            settings=settings,
            prompt=prompt,
            invalid_response=planner_response.content,
            send_llm_chat=send_llm_chat,
        )
    except LLMClientError:
        return replace(
            plan,
            usage=planner_response.usage,
            provider_error_code=_visualization_fallback_error_code(plan.fallback_reason),
            response_format=planner_response_format,
        )
    if repaired_response is None:
        return replace(
            plan,
            usage=planner_response.usage,
            provider_error_code=_visualization_fallback_error_code(plan.fallback_reason),
            response_format=planner_response_format,
        )

    repaired_plan = parse_visualization_planner_response(
        repaired_response.content,
        profile=profile,
        allowed_chart_types=allowed_chart_types,
    )
    if repaired_plan.fallback_reason is not None:
        return replace(
            plan,
            usage=_combine_usage(planner_response.usage, repaired_response.usage),
            provider_error_code=_visualization_fallback_error_code(plan.fallback_reason),
            response_format=planner_response_format,
        )
    return replace(
        repaired_plan,
        usage=_combine_usage(planner_response.usage, repaired_response.usage),
        response_format="json",
    )


def _build_backend_visualization_plan(
    *,
    question: str,
    profile: VisualizationResultProfile,
) -> VisualizationPlan | None:
    """Build a valid chart contract without relying on provider JSON discipline."""

    if profile.row_count == 0 or not profile.columns:
        return _table_only_plan("Empty or columnless results should stay as a table.")
    if _is_detail_or_list_result(question, profile):
        return _table_only_plan("Detail/list-style results should stay as a table.")

    chart_suggestions = [
        suggestion
        for suggestion in profile.suggestions
        if suggestion.chart_type != TABLE_VISUALIZATION_CHART_TYPE
    ]
    if not chart_suggestions:
        return _table_only_plan("No reliable chart shape was detected.")

    selected = _select_backend_chart_suggestion(question, chart_suggestions)
    if selected is None:
        return _table_only_plan("No reliable chart shape was detected.")
    return _plan_from_backend_suggestion(selected, profile=profile)


def _is_detail_or_list_result(question: str, profile: VisualizationResultProfile) -> bool:
    """Return whether the user/result shape is better represented as rows."""

    lowered_question = question.casefold()
    has_detail_intent = any(term in lowered_question for term in DETAIL_INTENT_TERMS)
    descriptive_columns = [
        column
        for column in profile.columns
        if column.inferred_type in {"nominal", "unknown"}
        and any(term in column.name.casefold() for term in DETAIL_FIELD_TERMS)
    ]
    quantitative_columns = [
        column for column in profile.columns if column.inferred_type == "quantitative"
    ]
    if has_detail_intent:
        return True
    # An aggregate result is a category label (often id and/or name) plus one or
    # more numeric measures. It is a chart, not a detail list, even when both an
    # id and a name label column are present.
    if quantitative_columns and len(descriptive_columns) <= 2:
        return False
    # Wide, attribute-heavy rows with little or no aggregation read as a table.
    if len(descriptive_columns) >= 3 and len(quantitative_columns) <= 1:
        return True
    if len(profile.columns) >= 4 and len(descriptive_columns) >= 3:
        return True
    return False


def _select_backend_chart_suggestion(
    question: str,
    suggestions: list[VisualizationSuggestion],
) -> VisualizationSuggestion | None:
    lowered_question = question.casefold()
    chart_priority: list[str] = []
    if any(term in lowered_question for term in TREND_INTENT_TERMS):
        chart_priority.append("line")
    if any(term in lowered_question for term in SHARE_INTENT_TERMS):
        chart_priority.extend(["donut", "pie"])
    if any(term in lowered_question for term in HISTOGRAM_INTENT_TERMS):
        chart_priority.append("histogram")
    if any(term in lowered_question for term in RANKING_INTENT_TERMS):
        chart_priority.append("bar")
    chart_priority.extend(["metric", "line", "bar", "donut", "histogram"])

    for chart_type in chart_priority:
        for suggestion in suggestions:
            if suggestion.chart_type == chart_type:
                return suggestion
    return suggestions[0] if suggestions else None


def _plan_from_backend_suggestion(
    suggestion: VisualizationSuggestion,
    *,
    profile: VisualizationResultProfile,
) -> VisualizationPlan:
    chart_type = suggestion.chart_type
    encoding = _encoding_from_suggestion(suggestion, profile=profile)
    if not encoding:
        return _table_only_plan("Backend chart contract could not be built safely.")
    return VisualizationPlan(
        status="chart",
        chart_type=chart_type,
        confidence=round(float(suggestion.confidence), 4),
        title=_backend_chart_title(chart_type, encoding),
        reason=suggestion.reason,
        encoding=encoding,
        sort=_backend_sort(chart_type, encoding),
        limits={"max_categories": DEFAULT_VISUALIZATION_CATEGORY_LIMIT}
        if chart_type in {"bar", "pie", "donut"}
        else {},
        validation_warnings=[],
        fallback_reason=None,
    )


def _encoding_from_suggestion(
    suggestion: VisualizationSuggestion,
    *,
    profile: VisualizationResultProfile,
) -> dict[str, VisualizationEncodingField]:
    columns = _canonical_profile_columns(profile)
    column_types: dict[str, VisualizationColumnType] = {
        column.name.casefold(): column.inferred_type
        for column in profile.columns
    }

    def field(name: str | None) -> VisualizationEncodingField | None:
        if not name:
            return None
        canonical = columns.get(name.casefold())
        if canonical is None:
            return None
        inferred_type = column_types.get(canonical.casefold(), "unknown")
        return VisualizationEncodingField(field=canonical, type=inferred_type)

    chart_type = suggestion.chart_type
    if chart_type in {"bar", "line"}:
        x = field(suggestion.fields.get("x"))
        y = field(suggestion.fields.get("y"))
        if x is None or y is None:
            return {}
        return {
            "x": x,
            "y": VisualizationEncodingField(field=y.field, type="quantitative"),
        }
    if chart_type in {"pie", "donut"}:
        category = field(suggestion.fields.get("category"))
        value = field(suggestion.fields.get("value"))
        if category is None or value is None:
            return {}
        return {
            "category": category,
            "value": VisualizationEncodingField(field=value.field, type="quantitative"),
        }
    if chart_type == "histogram":
        value = field(suggestion.fields.get("value"))
        if value is None:
            return {}
        return {"value": VisualizationEncodingField(field=value.field, type="quantitative")}
    if chart_type == "metric":
        value_field = (suggestion.fields.get("values") or "").split(",")[0].strip()
        value = field(value_field)
        if value is None:
            return {}
        return {"value": VisualizationEncodingField(field=value.field, type="quantitative")}
    return {}


def _backend_sort(
    chart_type: VisualizationSuggestionType,
    encoding: dict[str, VisualizationEncodingField],
) -> VisualizationSort | None:
    if chart_type not in {"bar", "pie", "donut"}:
        return None
    measure = encoding.get("y") or encoding.get("value")
    if measure is None:
        return None
    return VisualizationSort(field=measure.field, direction="descending")


def _backend_chart_title(
    chart_type: VisualizationSuggestionType,
    encoding: dict[str, VisualizationEncodingField],
) -> str:
    if chart_type == "metric":
        value = encoding.get("value")
        return _title_case_field(value.field if value else "Metric")
    if chart_type == "histogram":
        value = encoding.get("value")
        return f"{_title_case_field(value.field if value else 'Value')} Distribution"
    category = encoding.get("x") or encoding.get("category")
    measure = encoding.get("y") or encoding.get("value")
    if category is not None and measure is not None:
        return f"{_title_case_field(measure.field)} by {_title_case_field(category.field)}"
    return "Result chart"


def _title_case_field(field_name: str) -> str:
    return field_name.replace("_", " ").replace("-", " ").title()


def skipped_visualization_plan(reason: str) -> VisualizationPlan:
    """Build table-only visualization metadata for pipeline paths that skip planning."""

    return _fallback_plan(reason)


def _send_visualization_planner_request(
    *,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    prompt: str,
    send_llm_chat: VisualizationPlannerChatSender,
) -> VisualizationPlannerProviderResponse | None:
    """Send planner requests with JSON mode first, then text-mode fallback."""

    messages = [
        LLMMessage(role="system", content=VISUALIZATION_PLANNER_SYSTEM_PROMPT),
        LLMMessage(role="user", content=prompt),
    ]
    max_tokens = min(
        settings.visualization_planner_max_tokens,
        MAX_VISUALIZATION_PLANNER_RESPONSE_TOKENS,
    )
    last_error: LLMClientError | None = None
    for response_format in _visualization_response_formats(llm_connection, settings):
        try:
            result = send_llm_chat(
                llm_connection,
                settings,
                LLMChatRequest(
                    model="",
                    messages=messages,
                    temperature=0,
                    response_format=response_format,
                    max_tokens=max_tokens,
                    timeout_seconds=settings.visualization_planner_timeout_seconds,
                    seed=settings.llm_request_seed,
                    top_p=settings.llm_request_top_p,
                ),
            )
            return VisualizationPlannerProviderResponse(
                result=result,
                response_format=response_format,
            )
        except LLMClientError as error:
            if not _should_retry_visualization_provider_error(error):
                raise
            last_error = error
            continue
    if last_error is not None:
        raise last_error
    return None


def _send_visualization_planner_repair_request(
    *,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    prompt: str,
    invalid_response: str,
    send_llm_chat: VisualizationPlannerChatSender,
) -> LLMChatResult | None:
    """Retry invalid planner output once with a targeted JSON repair prompt."""

    max_tokens = min(
        settings.visualization_planner_max_tokens,
        MAX_VISUALIZATION_PLANNER_RESPONSE_TOKENS,
    )
    repair_prompt = (
        "The previous visualization planner response was invalid or failed "
        "the chart contract.\n"
        "Return exactly one minified JSON object that satisfies the original task.\n"
        "Do not include markdown, prose, comments, or code fences.\n\n"
        "Original task:\n"
        f"{prompt}\n\n"
        "Invalid response excerpt:\n"
        f"{_bounded_text(invalid_response, MAX_VISUALIZATION_REPAIR_RESPONSE_LENGTH)}"
    )
    messages = [
        LLMMessage(role="system", content=VISUALIZATION_PLANNER_REPAIR_SYSTEM_PROMPT),
        LLMMessage(role="user", content=repair_prompt),
    ]
    return send_llm_chat(
        llm_connection,
        settings,
        LLMChatRequest(
            model="",
            messages=messages,
            temperature=0,
            response_format="json",
            max_tokens=max_tokens,
            timeout_seconds=settings.visualization_planner_timeout_seconds,
            seed=settings.llm_request_seed,
            top_p=settings.llm_request_top_p,
        ),
    )


def _should_retry_visualization_provider_error(error: LLMClientError) -> bool:
    message = str(error)
    return not any(
        provider_error in message
        for provider_error in NON_RETRYABLE_VISUALIZATION_PROVIDER_ERRORS
    )


def _visualization_response_formats(
    llm_connection: LLMProviderConnection,
    settings: Settings,
) -> tuple[str | None, ...]:
    """Return planner response formats in provider-safe order."""

    if (
        llm_connection.provider_type == LLMProviderType.OPENAI_COMPATIBLE
        and not settings.openai_compatible_json_mode_enabled
    ):
        return (None,)
    return ("json", None)


def _visualization_provider_error_reason(error: LLMClientError) -> str:
    message = str(error)
    if "HTTP 429" in message:
        return "Visualization planner provider rate limit reached."
    if "ReadTimeout" in message or "timed out" in message.lower():
        return "Visualization planner provider request timed out."
    return f"Visualization planner provider request failed: {message}"


def _visualization_provider_error_code(error: LLMClientError) -> str:
    """Map provider failures into stable trace codes."""

    message = str(error)
    if "HTTP 429" in message:
        return "provider_rate_limited"
    if "ReadTimeout" in message or "timed out" in message.lower():
        return "provider_timeout"
    return "provider_request_failed"


def _visualization_fallback_error_code(reason: str | None) -> str | None:
    """Map planner validation fallbacks into stable trace codes."""

    if reason is None:
        return None
    if reason == VISUALIZATION_PLANNER_INVALID_JSON_FALLBACK:
        return "json_parse_failed"
    if reason.startswith("Planner response"):
        return "contract_validation_failed"
    return "planner_validation_failed"


def render_visualization_planner_prompt(
    *,
    question: str,
    sql_summary: str,
    profile: VisualizationResultProfile,
    allowed_chart_types: list[str] | None = None,
) -> str:
    """Render the visualization planner prompt with the deterministic profile."""

    return render_prompt(
        PromptName.VISUALIZATION_PLANNER,
        {
            "question": question,
            "sql_summary": sql_summary,
            "allowed_chart_types": _json_dump(
                allowed_chart_types or DEFAULT_ALLOWED_VISUALIZATION_CHART_TYPES
            ),
            "result_profile": _json_dump(profile.to_dict()),
        },
    )


def parse_visualization_planner_response(
    response_text: str,
    *,
    profile: VisualizationResultProfile,
    allowed_chart_types: list[str] | None = None,
) -> VisualizationPlan:
    """Parse and validate a visualization planner JSON response."""

    try:
        payload = json.loads(_extract_json_object_text(response_text))
    except json.JSONDecodeError:
        return _fallback_plan("Planner response was not valid JSON.")

    if not isinstance(payload, dict):
        return _fallback_plan("Planner response was not a JSON object.")

    validation_error = _validate_visualization_payload(
        payload,
        profile=profile,
        allowed_chart_types=allowed_chart_types,
    )
    if validation_error is not None:
        return _fallback_plan(validation_error)

    encoding = _parse_encoding(payload["encoding"], profile=profile)
    sort = _parse_sort(payload["sort"], profile=profile)
    return VisualizationPlan(
        status=payload["status"],
        chart_type=payload["chart_type"],
        confidence=round(float(payload["confidence"]), 4),
        title=_bounded_text(str(payload["title"]), MAX_VISUALIZATION_TITLE_LENGTH),
        reason=_bounded_text(str(payload["reason"]), MAX_VISUALIZATION_REASON_LENGTH),
        encoding=encoding,
        sort=sort,
        limits=_parse_limits(payload["limits"]),
        validation_warnings=[],
        fallback_reason=None,
    )


def _bounded_columns(columns: list[str], *, column_limit: int) -> list[str]:
    seen_columns: set[str] = set()
    bounded_columns: list[str] = []
    for raw_column in columns:
        column = str(raw_column)
        if column in seen_columns:
            continue
        seen_columns.add(column)
        bounded_columns.append(column)
        if len(bounded_columns) >= max(column_limit, 0):
            break
    return bounded_columns


def _normalize_row(
    row: Mapping[str, object],
    columns: Iterable[str],
    *,
    text_limit: int,
) -> dict[str, VisualizationCellValue]:
    return {
        column: _normalize_cell(row.get(column), text_limit=text_limit)
        for column in columns
    }


def _normalize_cell(value: object, *, text_limit: int) -> VisualizationCellValue:
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        return value if isfinite(value) else None
    if isinstance(value, Decimal):
        numeric_value = float(value)
        return numeric_value if isfinite(numeric_value) else None
    if isinstance(value, date | datetime):
        return value.isoformat()
    text = str(value)
    if len(text) <= text_limit:
        return text
    return f"{text[: max(text_limit - 3, 0)]}..."


def _profile_column(
    column: str,
    rows: list[dict[str, VisualizationCellValue]],
    *,
    category_limit: int,
) -> VisualizationColumnProfile:
    values = [row.get(column) for row in rows]
    non_null_values = [value for value in values if value is not None]
    numeric_values = [
        float(value)
        for value in non_null_values
        if isinstance(value, int | float) and not isinstance(value, bool)
    ]
    inferred_type = _infer_column_type(non_null_values)
    sample_values = _sample_distinct_values(non_null_values, category_limit=category_limit)
    return VisualizationColumnProfile(
        name=column,
        inferred_type=inferred_type,
        null_count=len(values) - len(non_null_values),
        distinct_count=len({str(value) for value in non_null_values}),
        sample_values=sample_values,
        numeric_min=min(numeric_values) if numeric_values else None,
        numeric_max=max(numeric_values) if numeric_values else None,
    )


def _infer_column_type(values: Sequence[VisualizationCellValue]) -> VisualizationColumnType:
    if not values:
        return "unknown"
    if all(isinstance(value, bool) for value in values):
        return "boolean"
    if all(isinstance(value, int | float) and not isinstance(value, bool) for value in values):
        return "quantitative"
    if all(isinstance(value, str) and _looks_temporal(value) for value in values):
        return "temporal"
    if all(isinstance(value, str | bool | int | float) for value in values):
        return "nominal"
    return "unknown"


def _looks_temporal(value: str) -> bool:
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def _sample_distinct_values(
    values: Sequence[VisualizationCellValue],
    *,
    category_limit: int,
) -> list[VisualizationCellValue]:
    samples: list[VisualizationCellValue] = []
    seen_values: set[str] = set()
    for value in values:
        key = str(value)
        if key in seen_values:
            continue
        seen_values.add(key)
        samples.append(value)
        if len(samples) >= max(category_limit, 0):
            break
    return samples


def _build_suggestions(
    columns: list[VisualizationColumnProfile],
    *,
    row_count: int,
) -> list[VisualizationSuggestion]:
    if row_count == 0 or not columns:
        return [
            VisualizationSuggestion(
                chart_type="table",
                confidence=1.0,
                reason="Empty or columnless results should stay as a table.",
            )
        ]

    quantitative_columns = [
        column for column in columns if column.inferred_type == "quantitative"
    ]
    temporal_columns = [column for column in columns if column.inferred_type == "temporal"]
    categorical_columns = [
        column
        for column in columns
        if column.inferred_type in {"nominal", "boolean"} and column.distinct_count <= 10
    ]
    suggestions: list[VisualizationSuggestion] = []

    if row_count == 1 and 1 <= len(quantitative_columns) <= 3:
        suggestions.append(
            VisualizationSuggestion(
                chart_type="metric",
                confidence=0.9,
                reason="Single-row quantitative results are suitable for KPI metrics.",
                fields={"values": ",".join(column.name for column in quantitative_columns)},
            )
        )
    if temporal_columns and quantitative_columns:
        suggestions.append(
            VisualizationSuggestion(
                chart_type="line",
                confidence=0.82,
                reason="Temporal and quantitative fields support a trend chart.",
                fields={"x": temporal_columns[0].name, "y": quantitative_columns[0].name},
            )
        )
    if categorical_columns and quantitative_columns and row_count > 1:
        suggestions.append(
            VisualizationSuggestion(
                chart_type="bar",
                confidence=0.8,
                reason="Categorical and quantitative fields support comparison.",
                fields={"x": categorical_columns[0].name, "y": quantitative_columns[0].name},
            )
        )
        if categorical_columns[0].distinct_count <= 7:
            suggestions.append(
                VisualizationSuggestion(
                    chart_type="donut",
                    confidence=0.62,
                    reason="A small category count can support a share chart.",
                    fields={
                        "category": categorical_columns[0].name,
                        "value": quantitative_columns[0].name,
                    },
                )
            )
    if len(columns) == 1 and quantitative_columns and row_count > 1:
        suggestions.append(
            VisualizationSuggestion(
                chart_type="histogram",
                confidence=0.7,
                reason="A single quantitative field can support a distribution view.",
                fields={"value": quantitative_columns[0].name},
            )
        )

    suggestions.append(
        VisualizationSuggestion(
            chart_type="table",
            confidence=0.55,
            reason="Table fallback remains available for exact result inspection.",
        )
    )
    return suggestions


def _extract_json_object_text(response_text: str) -> str:
    stripped_response = _strip_fenced_json(response_text)
    if stripped_response.startswith("{") and stripped_response.endswith("}"):
        return stripped_response
    extracted_object = _extract_balanced_json_object(stripped_response)
    return extracted_object or stripped_response


def _strip_fenced_json(response_text: str) -> str:
    stripped_response = response_text.strip()
    fenced_match = re.fullmatch(
        r"```(?:json)?\s*(?P<payload>.*?)\s*```",
        stripped_response,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if fenced_match is None:
        return stripped_response
    return fenced_match.group("payload").strip()


def _extract_balanced_json_object(value: str) -> str | None:
    start_index = value.find("{")
    if start_index < 0:
        return None

    depth = 0
    in_string = False
    is_escaped = False
    for index, character in enumerate(value[start_index:], start=start_index):
        if in_string:
            if is_escaped:
                is_escaped = False
            elif character == "\\":
                is_escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                return value[start_index : index + 1]
    return None


def _json_dump(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _validate_visualization_payload(
    payload: dict[str, object],
    *,
    profile: VisualizationResultProfile,
    allowed_chart_types: list[str] | None,
) -> str | None:
    expected_keys = {
        "status",
        "chart_type",
        "confidence",
        "title",
        "reason",
        "encoding",
        "sort",
        "limits",
    }
    payload_keys = set(payload)
    missing_keys = sorted(expected_keys - payload_keys)
    if missing_keys:
        return f"Planner response was missing required fields: {', '.join(missing_keys)}."
    extra_keys = sorted(payload_keys - expected_keys)
    if extra_keys:
        return f"Planner response included unsupported fields: {', '.join(extra_keys)}."

    status = payload["status"]
    if status not in ALLOWED_VISUALIZATION_STATUSES:
        return "Planner response included an unsupported status."

    chart_type = payload["chart_type"]
    renderable_chart_types = set(
        allowed_chart_types or DEFAULT_ALLOWED_VISUALIZATION_CHART_TYPES
    ) & ALLOWED_VISUALIZATION_CHART_TYPES
    if status == "chart" and chart_type not in renderable_chart_types:
        return "Chart planner responses must use a renderable chart type."
    if status != "chart" and chart_type != TABLE_VISUALIZATION_CHART_TYPE:
        return "Non-chart planner responses must use the table chart type."

    confidence = payload["confidence"]
    if isinstance(confidence, bool) or not isinstance(confidence, int | float):
        return "Planner response confidence was not a number."
    if not 0 <= float(confidence) <= 1:
        return "Planner response confidence was outside the allowed range."

    for key in ("title", "reason"):
        value = payload[key]
        if not isinstance(value, str) or not value.strip():
            return f"Planner response {key} must be a non-empty string."
        if _contains_unsafe_text(value):
            return f"Planner response {key} included unsafe text."

    encoding_error = _validate_encoding(payload["encoding"], profile=profile)
    if encoding_error is not None:
        return encoding_error

    chart_encoding_error = _validate_chart_encoding_requirements(payload)
    if chart_encoding_error is not None:
        return chart_encoding_error

    sort_error = _validate_sort(payload["sort"], profile=profile)
    if sort_error is not None:
        return sort_error

    limits_error = _validate_limits(payload["limits"])
    if limits_error is not None:
        return limits_error

    return None


def _validate_encoding(
    value: object,
    *,
    profile: VisualizationResultProfile,
) -> str | None:
    if not isinstance(value, dict):
        return "Planner response encoding must be an object."
    extra_keys = sorted(set(value) - ALLOWED_VISUALIZATION_ENCODING_KEYS)
    if extra_keys:
        return f"Planner response encoding included unsupported keys: {', '.join(extra_keys)}."

    profile_columns = _canonical_profile_columns(profile)
    for key, encoding_value in value.items():
        if not isinstance(key, str):
            return "Planner response encoding keys must be strings."
        if not isinstance(encoding_value, dict):
            return "Planner response encoding entries must be objects."
        encoding_keys = set(encoding_value)
        if encoding_keys != {"field", "type"}:
            return "Planner response encoding entries must include exactly field and type."
        field_name = encoding_value["field"]
        if not isinstance(field_name, str) or field_name.casefold() not in profile_columns:
            return "Planner response referenced an unknown result field."
        field_type = encoding_value["type"]
        if field_type not in ALLOWED_VISUALIZATION_ENCODING_TYPES:
            return "Planner response included an unsupported encoding type."
        if key in {"y", "value"} and field_type != "quantitative":
            return "Planner response measure encodings must be quantitative."

    return None


def _validate_chart_encoding_requirements(payload: dict[str, object]) -> str | None:
    if payload["status"] != "chart":
        return None
    chart_type = payload["chart_type"]
    encoding = payload["encoding"]
    if not isinstance(chart_type, str) or not isinstance(encoding, dict):
        return "Planner response chart encoding could not be validated."

    required_keys_by_chart_type = {
        "metric": {"value"},
        "bar": {"x", "y"},
        "line": {"x", "y"},
        "pie": {"category", "value"},
        "donut": {"category", "value"},
        "histogram": {"value"},
    }
    required_keys = required_keys_by_chart_type.get(chart_type, set())
    missing_keys = sorted(required_keys - set(encoding))
    if missing_keys:
        return (
            "Planner response encoding was missing required keys for "
            f"{chart_type}: {', '.join(missing_keys)}."
        )
    if "series" in encoding:
        series = encoding["series"]
        if not isinstance(series, dict) or series.get("type") not in {"nominal", "boolean"}:
            return "Planner response series encoding must be nominal or boolean."
    return None


def _validate_sort(
    value: object,
    *,
    profile: VisualizationResultProfile,
) -> str | None:
    if value is None or value == {}:
        return None
    if not isinstance(value, dict):
        return "Planner response sort must be an object."
    if set(value) != {"field", "direction"}:
        return "Planner response sort must include exactly field and direction."
    field_name = value["field"]
    profile_columns = _canonical_profile_columns(profile)
    if not isinstance(field_name, str) or field_name.casefold() not in profile_columns:
        return "Planner response sort referenced an unknown result field."
    if value["direction"] not in ALLOWED_VISUALIZATION_SORT_DIRECTIONS:
        return "Planner response sort included an unsupported direction."
    return None


def _validate_limits(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        return "Planner response limits must be an object."
    allowed_keys = {"max_categories"}
    extra_keys = sorted(set(value) - allowed_keys)
    if extra_keys:
        return f"Planner response limits included unsupported keys: {', '.join(extra_keys)}."
    max_categories = value.get("max_categories")
    if max_categories is None:
        return None
    if isinstance(max_categories, bool) or not isinstance(max_categories, int):
        return "Planner response max_categories must be an integer."
    if not 1 <= max_categories <= DEFAULT_VISUALIZATION_CATEGORY_LIMIT:
        return "Planner response max_categories was outside the allowed range."
    return None


def _parse_encoding(
    value: object,
    *,
    profile: VisualizationResultProfile,
) -> dict[str, VisualizationEncodingField]:
    if not isinstance(value, dict):
        return {}
    encoding: dict[str, VisualizationEncodingField] = {}
    profile_columns = _canonical_profile_columns(profile)
    for key, encoding_value in value.items():
        if not isinstance(key, str) or not isinstance(encoding_value, dict):
            continue
        field_name = encoding_value.get("field")
        field_type = encoding_value.get("type")
        if isinstance(field_name, str) and field_type in ALLOWED_VISUALIZATION_ENCODING_TYPES:
            canonical_field_name = profile_columns.get(field_name.casefold(), field_name)
            encoding[key] = VisualizationEncodingField(
                field=canonical_field_name,
                type=field_type,
            )
    return encoding


def _parse_sort(
    value: object,
    *,
    profile: VisualizationResultProfile,
) -> VisualizationSort | None:
    if not isinstance(value, dict) or value == {}:
        return None
    field_name = value.get("field")
    direction = value.get("direction")
    if isinstance(field_name, str) and direction in ALLOWED_VISUALIZATION_SORT_DIRECTIONS:
        canonical_field_name = _canonical_profile_columns(profile).get(
            field_name.casefold(),
            field_name,
        )
        return VisualizationSort(field=canonical_field_name, direction=direction)
    return None


def _canonical_profile_columns(profile: VisualizationResultProfile) -> dict[str, str]:
    """Map result field names case-insensitively while preserving rendered names."""

    return {column.name.casefold(): column.name for column in profile.columns}


def _parse_limits(value: object) -> dict[str, int]:
    if not isinstance(value, dict):
        return {}
    max_categories = value.get("max_categories")
    if isinstance(max_categories, int) and not isinstance(max_categories, bool):
        return {"max_categories": max_categories}
    return {}


def _fallback_plan(
    reason: str,
    *,
    provider_error_code: str | None = None,
) -> VisualizationPlan:
    return VisualizationPlan(
        status="table_only",
        chart_type="table",
        confidence=0.0,
        title="Result table",
        reason="Visualization planner fell back to a table.",
        encoding={},
        sort=None,
        limits={},
        validation_warnings=[reason],
        fallback_reason=reason,
        provider_error_code=provider_error_code,
    )


def _table_only_plan(reason: str) -> VisualizationPlan:
    return VisualizationPlan(
        status="table_only",
        chart_type="table",
        confidence=0.85,
        title="Result table",
        reason=reason,
        encoding={},
        sort=None,
        limits={},
        validation_warnings=[],
        fallback_reason=None,
    )


def _combine_usage(
    first: LLMUsageMetadata | None,
    second: LLMUsageMetadata | None,
) -> LLMUsageMetadata | None:
    if first is None:
        return second
    if second is None:
        return first
    return LLMUsageMetadata(
        input_tokens=_sum_optional_tokens(first.input_tokens, second.input_tokens),
        output_tokens=_sum_optional_tokens(first.output_tokens, second.output_tokens),
        total_tokens=_sum_optional_tokens(first.total_tokens, second.total_tokens),
    )


def _sum_optional_tokens(first: int | None, second: int | None) -> int | None:
    if first is None and second is None:
        return None
    return (first or 0) + (second or 0)


def _bounded_text(value: str, max_length: int) -> str:
    stripped_value = value.strip()
    if len(stripped_value) <= max_length:
        return stripped_value
    return stripped_value[: max(max_length - 3, 0)].rstrip() + "..."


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
