from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from decimal import Decimal
from math import isfinite
from time import perf_counter
from typing import Literal

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.json_extraction import extract_json_object_text
from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMChatResult,
    LLMMessage,
    LLMUsageMetadata,
)
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.platform.query.prompt_security import harden_system_prompt
from sql_assistant.prompts import PromptName, render_prompt

VisualizationColumnType = Literal["quantitative", "temporal", "nominal", "boolean", "unknown"]
VisualizationSuggestionType = Literal[
    "table",
    "metric",
    "bar",
    "line",
    "pie",
    "donut",
    "histogram",
    "area",
    "stacked_bar",
    "grouped_bar",
    "scatter",
    "combo",
]
VisualizationPlannerStatus = Literal["chart", "table_only", "not_applicable", "error"]
VisualizationSelectionSource = Literal["deterministic", "llm", "fallback"]
VisualizationSortDirection = Literal["ascending", "descending"]
VisualizationCellValue = str | int | float | bool | None

ALLOWED_VISUALIZATION_STATUSES = {"chart", "table_only", "not_applicable", "error"}
ALLOWED_VISUALIZATION_CHART_TYPES = {
    "metric",
    "bar",
    "line",
    "pie",
    "donut",
    "histogram",
    "area",
    "stacked_bar",
    "grouped_bar",
    "scatter",
    "combo",
}
TABLE_VISUALIZATION_CHART_TYPE = "table"
ALLOWED_VISUALIZATION_ENCODING_KEYS = {"x", "y", "y2", "series", "category", "value"}
ALLOWED_VISUALIZATION_ENCODING_TYPES = {"nominal", "quantitative", "temporal", "boolean"}
# Encoding keys that must always resolve to a numeric measure.
QUANTITATIVE_ENCODING_KEYS = {"y", "y2", "value"}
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
# Terms that make a cumulative/running measure over time plausible (area vs line).
CUMULATIVE_INTENT_TERMS = (
    "cumulative",
    "running total",
    "running",
    "kümülatif",
    "birikimli",
)
# Column-name tokens that make a part-of-whole (share) reading plausible.
PART_OF_WHOLE_FIELD_TERMS = (
    "share",
    "percent",
    "pct",
    "ratio",
    "proportion",
    "oran",
    "pay",
    "yüzde",
)
PART_OF_WHOLE_DONUT_MAX_CATEGORIES = 6
# Above this, a single-category bar keeps only the top-N slice and notes it.
BAR_TOP_N_CARDINALITY = DEFAULT_VISUALIZATION_CATEGORY_LIMIT
# A very high-cardinality categorical is better read as a table than a bar.
BAR_TO_TABLE_CARDINALITY = 60
# A stacked/grouped bar's series (colour) dimension must stay small to read.
MAX_SERIES_DIMENSION_CARDINALITY = 8
# Both dimensions of a two-dimension breakdown must stay bounded to read.
MAX_BREAKDOWN_DIMENSION_CARDINALITY = 24
DEFAULT_ALLOWED_VISUALIZATION_CHART_TYPES = [
    "metric",
    "bar",
    "line",
    "area",
    "pie",
    "donut",
    "histogram",
    "scatter",
    "stacked_bar",
    "grouped_bar",
    "combo",
]
VISUALIZATION_PLANNER_SYSTEM_PROMPT = harden_system_prompt(
    "You are a strict JSON visualization planner. Return exactly one JSON object."
)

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
    selection_source: VisualizationSelectionSource = "deterministic"
    selection_reason: str | None = None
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
            "selection_source": self.selection_source,
            "selection_reason": self.selection_reason,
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
    allow_llm_result_data: bool = True,
    timeout_seconds: float | None = None,
    send_llm_chat: VisualizationPlannerChatSender = send_chat_request,
) -> VisualizationPlan:
    """Select a visualization deterministically first, with the LLM as tie-breaker.

    A deterministic pre-classifier reads the result profile and, when it is
    confident, owns the decision outright (``selection_source`` = ``deterministic``).
    Only genuinely ambiguous shapes are handed to the LLM, and then only to pick
    one chart type from a shortlist whose members share a single encoding, so the
    backend always owns the validated encoding. Every path degrades to a table.
    """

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

    classification = classify_result_visualization(
        question=context.question,
        profile=profile,
    )
    if classification.decision == "table":
        return _classified_table_plan(classification)
    if classification.decision == "chart":
        return _plan_from_classification(
            classification,
            selection_source="deterministic",
            selection_reason=(
                "Deterministic pre-classifier matched a confident "
                f"{classification.chart_type} shape."
            ),
        )

    # Ambiguous: the shortlisted chart types share one encoding, so the LLM only
    # breaks the tie on chart_type; the backend still owns the validated encoding.
    resolved_timeout_seconds = (
        settings.visualization_planner_timeout_seconds
        if timeout_seconds is None
        else timeout_seconds
    )
    if (
        not settings.visualization_planner_llm_enabled
        or not allow_llm_result_data
        or resolved_timeout_seconds <= 0
    ):
        disabled_reason = (
            "LLM result sharing is disabled."
            if not allow_llm_result_data
            else "Pipeline time budget expired."
            if resolved_timeout_seconds <= 0
            else "LLM tie-breaker disabled."
        )
        return _plan_from_classification(
            classification,
            selection_source="deterministic",
            selection_reason=(
                f"Ambiguous {'/'.join(classification.shortlist)} shape; used the "
                f"deterministic default '{classification.chart_type}' "
                f"({disabled_reason})"
            ),
        )
    return _resolve_ambiguous_with_llm(
        classification=classification,
        context=context,
        profile=profile,
        llm_connection=llm_connection,
        settings=settings,
        timeout_seconds=resolved_timeout_seconds,
        send_llm_chat=send_llm_chat,
    )


def _resolve_ambiguous_with_llm(
    *,
    classification: VisualizationClassification,
    context: VisualizationPlannerContext,
    profile: VisualizationResultProfile,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    timeout_seconds: float,
    send_llm_chat: VisualizationPlannerChatSender,
) -> VisualizationPlan:
    """Ask the LLM to break the tie on chart type; keep the backend encoding."""

    shortlist = list(classification.shortlist)
    prompt = render_visualization_planner_prompt(
        question=context.question,
        sql_summary=context.sql_summary,
        profile=profile,
        allowed_chart_types=shortlist,
    )
    try:
        provider_response = _send_visualization_planner_request(
            llm_connection=llm_connection,
            settings=settings,
            prompt=prompt,
            timeout_seconds=timeout_seconds,
            send_llm_chat=send_llm_chat,
        )
    except LLMClientError as error:
        return _plan_from_classification(
            classification,
            selection_source="fallback",
            selection_reason=(
                "LLM tie-breaker failed "
                f"({_visualization_provider_error_reason(error)}); kept the "
                f"deterministic default '{classification.chart_type}'."
            ),
            provider_error_code=_visualization_provider_error_code(error),
        )
    if provider_response is None:
        return _plan_from_classification(
            classification,
            selection_source="fallback",
            selection_reason=(
                "LLM tie-breaker request failed; kept the deterministic default "
                f"'{classification.chart_type}'."
            ),
            provider_error_code="provider_request_failed",
        )

    chosen_type = _extract_chart_type_choice(provider_response.result.content, shortlist)
    if chosen_type is None:
        return _plan_from_classification(
            classification,
            selection_source="fallback",
            selection_reason=(
                "LLM tie-breaker returned no shortlisted chart type; kept the "
                f"deterministic default '{classification.chart_type}'."
            ),
            usage=provider_response.result.usage,
            response_format=provider_response.response_format,
            provider_error_code="contract_validation_failed",
        )
    return _plan_from_classification(
        replace(classification, chart_type=chosen_type),
        selection_source="llm",
        selection_reason=(
            f"LLM tie-breaker chose '{chosen_type}' among {', '.join(shortlist)}."
        ),
        usage=provider_response.result.usage,
        response_format=provider_response.response_format,
    )


def _extract_chart_type_choice(
    response_text: str,
    shortlist: Sequence[VisualizationSuggestionType],
) -> VisualizationSuggestionType | None:
    """Read a shortlisted ``chart_type`` from a planner JSON response, if present."""

    try:
        payload = json.loads(_extract_json_object_text(response_text))
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    chart_type = payload.get("chart_type")
    if not isinstance(chart_type, str):
        return None
    for candidate in shortlist:
        if candidate == chart_type:
            return candidate
    return None


def _plan_from_classification(
    classification: VisualizationClassification,
    *,
    selection_source: VisualizationSelectionSource,
    selection_reason: str,
    usage: LLMUsageMetadata | None = None,
    response_format: str | None = None,
    provider_error_code: str | None = None,
) -> VisualizationPlan:
    """Build a chart plan from a classifier decision with a recorded source."""

    return VisualizationPlan(
        status="chart",
        chart_type=classification.chart_type,
        confidence=round(float(classification.confidence), 4),
        title=_chart_title(classification.chart_type, classification.encoding),
        reason=classification.reason,
        encoding=classification.encoding,
        sort=classification.sort,
        limits=classification.limits,
        validation_warnings=[],
        fallback_reason=None,
        selection_source=selection_source,
        selection_reason=selection_reason,
        usage=usage,
        response_format=response_format,
        provider_error_code=provider_error_code,
    )


def _classified_table_plan(classification: VisualizationClassification) -> VisualizationPlan:
    """Build a deterministic table-only plan from a classifier decision."""

    return VisualizationPlan(
        status="table_only",
        chart_type="table",
        confidence=round(float(classification.confidence), 4),
        title="Result table",
        reason=classification.reason,
        encoding={},
        sort=None,
        limits={},
        validation_warnings=[],
        fallback_reason=None,
        selection_source="deterministic",
        selection_reason=classification.reason,
    )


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


@dataclass(frozen=True)
class VisualizationClassification:
    """Deterministic pre-classification of a bounded result profile.

    ``decision`` is one of ``chart`` (confident, backend owns everything),
    ``table`` (confident non-chart), or ``ambiguous`` (the LLM picks one type
    from ``shortlist`` — whose members share this single ``encoding``).
    """

    decision: Literal["chart", "table", "ambiguous"]
    chart_type: VisualizationSuggestionType
    encoding: dict[str, VisualizationEncodingField] = field(default_factory=dict)
    confidence: float = 0.85
    reason: str = ""
    shortlist: tuple[VisualizationSuggestionType, ...] = ()
    sort: VisualizationSort | None = None
    limits: dict[str, int] = field(default_factory=dict)


def classify_result_visualization(
    *,
    question: str,
    profile: VisualizationResultProfile,
) -> VisualizationClassification:
    """Classify a result profile into a confident or ambiguous chart decision.

    The rules are ordered so the most specific, least ambiguous shapes win first.
    Only the two-dimension breakdown (stacked vs grouped bar) is left ambiguous —
    both members share one encoding, so the LLM only has to pick a chart type.
    """

    if profile.row_count == 0 or not profile.columns:
        return _table_classification("Empty or columnless results should stay as a table.")
    if _is_detail_or_list_result(question, profile):
        return _table_classification("Detail/list-style results should stay as a table.")

    lowered_question = question.casefold()
    numerics = [column for column in profile.columns if column.inferred_type == "quantitative"]
    temporals = [column for column in profile.columns if column.inferred_type == "temporal"]
    categoricals = [
        column for column in profile.columns if column.inferred_type in {"nominal", "boolean"}
    ]
    dimensions = _genuine_dimensions(categoricals)

    # 1. One row of a few measures is a KPI, not a chart.
    if profile.row_count == 1 and 1 <= len(numerics) <= 3:
        return _chart_classification(
            "metric",
            {"value": _encoding_field(numerics[0], force_type="quantitative")},
            confidence=0.9,
            reason="A single row of one to three measures reads best as KPI metrics.",
        )

    # 2. A measure over a time axis is a trend (area when it is cumulative).
    if temporals and numerics:
        encoding: dict[str, VisualizationEncodingField] = {
            "x": _encoding_field(temporals[0], force_type="temporal"),
            "y": _encoding_field(numerics[0], force_type="quantitative"),
        }
        series = _small_series_dimension(dimensions, profile)
        if series is not None:
            encoding["series"] = _encoding_field(series)
        if _cumulative_semantics(lowered_question, numerics[0]):
            return _chart_classification(
                "area",
                encoding,
                confidence=0.8,
                reason="A cumulative measure over time reads best as an area chart.",
            )
        return _chart_classification(
            "line",
            encoding,
            confidence=0.85,
            reason="A measure over a time axis reads best as a line chart.",
        )

    # 3. A lone quantitative column is a distribution.
    if len(profile.columns) == 1 and numerics and profile.row_count > 1:
        return _chart_classification(
            "histogram",
            {"value": _encoding_field(numerics[0], force_type="quantitative")},
            confidence=0.7,
            reason="A single quantitative column reads best as a distribution.",
        )

    # 4. Two independent measures (no grouping dimension) is a correlation.
    if len(numerics) == 2 and not dimensions and not temporals and profile.row_count > 1:
        return _chart_classification(
            "scatter",
            {
                "x": _encoding_field(numerics[0], force_type="quantitative"),
                "y": _encoding_field(numerics[1], force_type="quantitative"),
            },
            confidence=0.75,
            reason="Two independent measures read best as a scatter plot.",
        )

    # 5. Two dimensions x one measure -> stacked vs grouped bar (the ambiguous case).
    if len(dimensions) == 2 and numerics and profile.row_count > 1:
        breakdown = _breakdown_encoding(dimensions, numerics[0], profile)
        if breakdown is not None:
            encoding, base_reason = breakdown
            default_type: VisualizationSuggestionType = (
                "stacked_bar"
                if _part_of_whole_plausible(lowered_question, numerics)
                else "grouped_bar"
            )
            return VisualizationClassification(
                decision="ambiguous",
                chart_type=default_type,
                encoding=encoding,
                confidence=0.6,
                reason=base_reason,
                shortlist=("grouped_bar", "stacked_bar"),
                limits={"max_categories": DEFAULT_VISUALIZATION_CATEGORY_LIMIT},
            )

    # 6. One category compared by a measure -> share chart or bar.
    category = _primary_category(dimensions)
    if category is not None and numerics and profile.row_count > 1:
        measure = numerics[0]
        distinct_categories = _estimated_cardinality(category, profile)
        if (
            len(numerics) == 1
            and distinct_categories <= PART_OF_WHOLE_DONUT_MAX_CATEGORIES
            and _part_of_whole_plausible(lowered_question, numerics)
        ):
            share_type: VisualizationSuggestionType = (
                "pie" if "pie" in lowered_question else "donut"
            )
            return _chart_classification(
                share_type,
                {
                    "category": _encoding_field(category),
                    "value": _encoding_field(measure, force_type="quantitative"),
                },
                confidence=0.7,
                reason="A small set of parts of a whole reads best as a share chart.",
                sort=VisualizationSort(field=measure.name, direction="descending"),
                limits={"max_categories": PART_OF_WHOLE_DONUT_MAX_CATEGORIES},
            )
        if distinct_categories > BAR_TO_TABLE_CARDINALITY:
            return _table_classification(
                "Too many categories to chart clearly; a table is safer."
            )
        if len(numerics) >= 2:
            reason = (
                "Multiple measures on one axis would mislead; charting the primary "
                f"measure '{measure.name}' as a bar."
            )
        elif distinct_categories > BAR_TOP_N_CARDINALITY:
            reason = (
                f"High-cardinality category; charting the top {BAR_TOP_N_CARDINALITY} "
                "by the measure as a bar."
            )
        else:
            reason = "A category compared by a measure reads best as a bar chart."
        return _chart_classification(
            "bar",
            {
                "x": _encoding_field(category),
                "y": _encoding_field(measure, force_type="quantitative"),
            },
            confidence=0.8,
            reason=reason,
            sort=VisualizationSort(field=measure.name, direction="descending"),
            limits={"max_categories": BAR_TOP_N_CARDINALITY},
        )

    return _table_classification("No reliable chart shape was detected.")


def _chart_classification(
    chart_type: VisualizationSuggestionType,
    encoding: dict[str, VisualizationEncodingField],
    *,
    confidence: float,
    reason: str,
    sort: VisualizationSort | None = None,
    limits: dict[str, int] | None = None,
) -> VisualizationClassification:
    """Build a confident chart classification."""

    return VisualizationClassification(
        decision="chart",
        chart_type=chart_type,
        encoding=encoding,
        confidence=confidence,
        reason=reason,
        sort=sort,
        limits=limits or {},
    )


def _table_classification(reason: str) -> VisualizationClassification:
    """Build a confident table classification."""

    return VisualizationClassification(
        decision="table",
        chart_type="table",
        confidence=0.85,
        reason=reason,
    )


def _encoding_field(
    column: VisualizationColumnProfile,
    *,
    force_type: VisualizationColumnType | None = None,
) -> VisualizationEncodingField:
    """Build an encoding field, optionally forcing the renderer's treatment."""

    return VisualizationEncodingField(field=column.name, type=force_type or column.inferred_type)


def _has_field_token(name: str, tokens: tuple[str, ...]) -> bool:
    """Return whether a column name contains any of the given tokens."""

    lowered = name.casefold()
    return any(token in lowered for token in tokens)


def _genuine_dimensions(
    categoricals: list[VisualizationColumnProfile],
) -> list[VisualizationColumnProfile]:
    """Collapse an id + its label (one entity) into a single grouping dimension.

    ``customerid`` + ``companyname`` describe one entity, not two independent
    dimensions, so they must not be read as a two-dimension breakdown.
    """

    identifiers = [column for column in categoricals if _has_field_token(column.name, ("id",))]
    labels = [
        column
        for column in categoricals
        if _has_field_token(column.name, ("name", "title", "label", "company"))
    ]
    if len(categoricals) == 2 and identifiers and labels:
        return [labels[0]]
    return categoricals


def _primary_category(
    dimensions: list[VisualizationColumnProfile],
) -> VisualizationColumnProfile | None:
    """Return the leading grouping dimension, if any."""

    return dimensions[0] if dimensions else None


def _estimated_cardinality(
    column: VisualizationColumnProfile,
    profile: VisualizationResultProfile,
) -> int:
    """Estimate a column's true cardinality beyond the bounded sample rows.

    The planner profiles only a handful of sample rows, so ``distinct_count``
    saturates at the sample size. When every sampled value was distinct, the
    full result (one row per group in aggregates) is the better estimate.
    """

    sampled_rows = len(profile.sample_rows)
    if sampled_rows > 0 and column.distinct_count >= sampled_rows:
        return max(column.distinct_count, profile.row_count)
    return column.distinct_count


def _small_series_dimension(
    dimensions: list[VisualizationColumnProfile],
    profile: VisualizationResultProfile,
) -> VisualizationColumnProfile | None:
    """Return a low-cardinality dimension usable as a colour series, if any."""

    for column in dimensions:
        if _estimated_cardinality(column, profile) <= MAX_SERIES_DIMENSION_CARDINALITY:
            return column
    return None


def _breakdown_encoding(
    dimensions: list[VisualizationColumnProfile],
    measure: VisualizationColumnProfile,
    profile: VisualizationResultProfile,
) -> tuple[dict[str, VisualizationEncodingField], str] | None:
    """Build the shared encoding for a two-dimension bar breakdown, if readable."""

    ordered = sorted(
        dimensions,
        key=lambda column: _estimated_cardinality(column, profile),
        reverse=True,
    )
    x_dimension, series_dimension = ordered[0], ordered[1]
    if _estimated_cardinality(series_dimension, profile) > MAX_SERIES_DIMENSION_CARDINALITY:
        return None
    if _estimated_cardinality(x_dimension, profile) > MAX_BREAKDOWN_DIMENSION_CARDINALITY:
        return None
    encoding = {
        "x": _encoding_field(x_dimension),
        "y": _encoding_field(measure, force_type="quantitative"),
        "series": _encoding_field(series_dimension),
    }
    reason = (
        f"A measure split across {x_dimension.name} and {series_dimension.name} "
        "reads best as a multi-series bar."
    )
    return encoding, reason


def _cumulative_semantics(
    lowered_question: str,
    measure: VisualizationColumnProfile,
) -> bool:
    """Return whether a temporal measure reads as a cumulative running total."""

    if any(term in lowered_question for term in CUMULATIVE_INTENT_TERMS):
        return True
    return _has_field_token(
        measure.name, ("cumulative", "running", "cumul", "kümülatif", "birikimli")
    )


def _part_of_whole_plausible(
    lowered_question: str,
    numerics: list[VisualizationColumnProfile],
) -> bool:
    """Return whether a part-of-whole (share) reading is plausible for the result."""

    if any(term in lowered_question for term in SHARE_INTENT_TERMS):
        return True
    return len(numerics) == 1 and _has_field_token(numerics[0].name, PART_OF_WHOLE_FIELD_TERMS)


def _chart_title(
    chart_type: VisualizationSuggestionType,
    encoding: dict[str, VisualizationEncodingField],
) -> str:
    """Build a short, neutral chart title from the encoding fields."""

    if chart_type == "metric":
        value = encoding.get("value")
        return _title_case_field(value.field if value else "Metric")
    if chart_type == "histogram":
        value = encoding.get("value")
        return f"{_title_case_field(value.field if value else 'Value')} Distribution"
    if chart_type == "scatter":
        x = encoding.get("x")
        y = encoding.get("y")
        if x is not None and y is not None:
            return f"{_title_case_field(y.field)} vs {_title_case_field(x.field)}"
        return "Scatter plot"
    if chart_type == "combo":
        x = encoding.get("x")
        y = encoding.get("y")
        y2 = encoding.get("y2")
        if x is not None and y is not None and y2 is not None:
            return (
                f"{_title_case_field(y.field)} and {_title_case_field(y2.field)} "
                f"by {_title_case_field(x.field)}"
            )
    category = encoding.get("x") or encoding.get("category")
    measure = encoding.get("y") or encoding.get("value")
    series = encoding.get("series")
    if category is not None and measure is not None:
        if chart_type in {"stacked_bar", "grouped_bar"} and series is not None:
            return (
                f"{_title_case_field(measure.field)} by {_title_case_field(category.field)} "
                f"and {_title_case_field(series.field)}"
            )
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
    timeout_seconds: float,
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
    started_at = perf_counter()
    for response_format in _visualization_response_formats(llm_connection, settings):
        remaining_timeout_seconds = timeout_seconds - (perf_counter() - started_at)
        if remaining_timeout_seconds <= 0:
            break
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
                    timeout_seconds=remaining_timeout_seconds,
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
        llm_connection.provider_type
        in (LLMProviderType.OPENAI_COMPATIBLE, LLMProviderType.LOCAL)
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


def render_visualization_planner_prompt(
    *,
    question: str,
    sql_summary: str,
    profile: VisualizationResultProfile,
    allowed_chart_types: Sequence[str] | None = None,
) -> str:
    """Render the visualization planner prompt with the deterministic profile."""

    resolved_chart_types = (
        list(allowed_chart_types)
        if allowed_chart_types
        else DEFAULT_ALLOWED_VISUALIZATION_CHART_TYPES
    )
    return render_prompt(
        PromptName.VISUALIZATION_PLANNER,
        {
            "question": question,
            "sql_summary": sql_summary,
            "allowed_chart_types": _json_dump(resolved_chart_types),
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
        selection_source="llm",
        selection_reason="Validated LLM planner response.",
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
    return extract_json_object_text(response_text)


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
        if key in QUANTITATIVE_ENCODING_KEYS and field_type != "quantitative":
            return "Planner response measure encodings must be quantitative."

    return None


def _validate_chart_encoding_requirements(payload: dict[str, object]) -> str | None:
    if payload["status"] != "chart":
        return None
    chart_type = payload["chart_type"]
    encoding = payload["encoding"]
    if not isinstance(chart_type, str) or not isinstance(encoding, dict):
        return "Planner response chart encoding could not be validated."

    required_keys_by_chart_type: dict[str, set[str]] = {
        "metric": {"value"},
        "bar": {"x", "y"},
        "line": {"x", "y"},
        "area": {"x", "y"},
        "pie": {"category", "value"},
        "donut": {"category", "value"},
        "histogram": {"value"},
        "scatter": {"x", "y"},
        "stacked_bar": {"x", "y", "series"},
        "grouped_bar": {"x", "y", "series"},
        "combo": {"x", "y", "y2"},
    }
    required_keys = required_keys_by_chart_type.get(chart_type, set())
    missing_keys = sorted(required_keys - set(encoding))
    if missing_keys:
        return (
            "Planner response encoding was missing required keys for "
            f"{chart_type}: {', '.join(missing_keys)}."
        )
    # A scatter's x axis is a measure too, not a category.
    if chart_type == "scatter":
        x_encoding = encoding.get("x")
        if not isinstance(x_encoding, dict) or x_encoding.get("type") != "quantitative":
            return "Planner response scatter x encoding must be quantitative."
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
        selection_source="fallback",
        selection_reason=reason,
        provider_error_code=provider_error_code,
    )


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
