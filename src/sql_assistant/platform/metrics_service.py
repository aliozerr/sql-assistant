from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from sqlalchemy.orm import Session

from sql_assistant.platform.models import UsageEvent, Workspace
from sql_assistant.platform.usage_event_service import list_usage_events_for_workspace


@dataclass(frozen=True)
class MetricsTotals:
    """Workspace-wide aggregate metrics derived from usage events."""

    event_count: int
    succeeded_count: int
    failed_count: int
    skipped_count: int
    success_rate: float | None
    average_duration_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    estimated_cost_usd: float | None


@dataclass(frozen=True)
class MetricsCount:
    """Named count used for chart-friendly breakdowns."""

    name: str
    count: int


@dataclass(frozen=True)
class MetricsOperationSummary:
    """Aggregate metrics for one measured operation type."""

    operation_type: str
    event_count: int
    succeeded_count: int
    failed_count: int
    skipped_count: int
    average_duration_ms: float | None
    total_tokens: int | None
    estimated_cost_usd: float | None


@dataclass(frozen=True)
class MetricsModelSummary:
    """Aggregate metrics for one provider/model pairing."""

    provider_type: str | None
    model: str | None
    event_count: int
    average_duration_ms: float | None
    total_tokens: int | None
    estimated_cost_usd: float | None


@dataclass(frozen=True)
class MetricsDailyUsage:
    """Aggregate usage metrics for one calendar day."""

    date: date
    event_count: int
    average_duration_ms: float | None
    total_tokens: int | None
    estimated_cost_usd: float | None


@dataclass(frozen=True)
class WorkspaceMetricsSummary:
    """Secretless workspace metrics summary for dashboards."""

    totals: MetricsTotals
    status_counts: list[MetricsCount]
    operation_counts: list[MetricsCount]
    operation_summaries: list[MetricsOperationSummary]
    model_summaries: list[MetricsModelSummary]
    daily_usage: list[MetricsDailyUsage]


def get_workspace_metrics_summary(
    session: Session,
    workspace: Workspace,
) -> WorkspaceMetricsSummary:
    """Return a secretless aggregate metrics summary for a workspace."""

    events = list_usage_events_for_workspace(session, workspace)
    status_counts = _count_by(events, lambda event: event.status.value)
    operation_counts = _count_by(events, lambda event: event.operation_type.value)
    return WorkspaceMetricsSummary(
        totals=_build_totals(events, status_counts),
        status_counts=_counts_to_list(status_counts),
        operation_counts=_counts_to_list(operation_counts),
        operation_summaries=_build_operation_summaries(events),
        model_summaries=_build_model_summaries(events),
        daily_usage=_build_daily_usage(events),
    )


def _build_totals(
    events: list[UsageEvent],
    status_counts: dict[str, int],
) -> MetricsTotals:
    event_count = len(events)
    succeeded_count = status_counts.get("succeeded", 0)
    return MetricsTotals(
        event_count=event_count,
        succeeded_count=succeeded_count,
        failed_count=status_counts.get("failed", 0),
        skipped_count=status_counts.get("skipped", 0),
        success_rate=_rate(succeeded_count, event_count),
        average_duration_ms=_average_optional(event.duration_ms for event in events),
        input_tokens=_sum_optional(event.input_tokens for event in events),
        output_tokens=_sum_optional(event.output_tokens for event in events),
        total_tokens=_sum_optional(event.total_tokens for event in events),
        estimated_cost_usd=_sum_float_optional(event.estimated_cost_usd for event in events),
    )


def _build_operation_summaries(events: list[UsageEvent]) -> list[MetricsOperationSummary]:
    grouped_events: dict[str, list[UsageEvent]] = defaultdict(list)
    for event in events:
        grouped_events[event.operation_type.value].append(event)
    summaries = []
    for operation_type, operation_events in grouped_events.items():
        status_counts = _count_by(operation_events, lambda event: event.status.value)
        summaries.append(
            MetricsOperationSummary(
                operation_type=operation_type,
                event_count=len(operation_events),
                succeeded_count=status_counts.get("succeeded", 0),
                failed_count=status_counts.get("failed", 0),
                skipped_count=status_counts.get("skipped", 0),
                average_duration_ms=_average_optional(
                    event.duration_ms for event in operation_events
                ),
                total_tokens=_sum_optional(event.total_tokens for event in operation_events),
                estimated_cost_usd=_sum_float_optional(
                    event.estimated_cost_usd for event in operation_events
                ),
            )
        )
    return sorted(summaries, key=lambda summary: (-summary.event_count, summary.operation_type))


def _build_model_summaries(events: list[UsageEvent]) -> list[MetricsModelSummary]:
    grouped_events: dict[tuple[str | None, str | None], list[UsageEvent]] = defaultdict(list)
    for event in events:
        grouped_events[_model_summary_key(event)].append(event)
    summaries = []
    for (provider_type, model), model_events in grouped_events.items():
        summaries.append(
            MetricsModelSummary(
                provider_type=provider_type,
                model=model,
                event_count=len(model_events),
                average_duration_ms=_average_optional(event.duration_ms for event in model_events),
                total_tokens=_sum_optional(event.total_tokens for event in model_events),
                estimated_cost_usd=_sum_float_optional(
                    event.estimated_cost_usd for event in model_events
                ),
            )
        )
    return sorted(
        summaries,
        key=lambda summary: (
            -summary.event_count,
            summary.provider_type or "",
            summary.model or "",
        ),
    )


def _build_daily_usage(events: list[UsageEvent]) -> list[MetricsDailyUsage]:
    grouped_events: dict[date, list[UsageEvent]] = defaultdict(list)
    for event in events:
        grouped_events[event.created_at.date()].append(event)
    summaries = []
    for usage_date, daily_events in grouped_events.items():
        summaries.append(
            MetricsDailyUsage(
                date=usage_date,
                event_count=len(daily_events),
                average_duration_ms=_average_optional(event.duration_ms for event in daily_events),
                total_tokens=_sum_optional(event.total_tokens for event in daily_events),
                estimated_cost_usd=_sum_float_optional(
                    event.estimated_cost_usd for event in daily_events
                ),
            )
        )
    return sorted(summaries, key=lambda summary: summary.date)


def _model_summary_key(event: UsageEvent) -> tuple[str | None, str | None]:
    provider_type = event.metadata_json.get("provider_type")
    return (
        provider_type if isinstance(provider_type, str) else None,
        event.model,
    )


def _counts_to_list(counts: dict[str, int]) -> list[MetricsCount]:
    return [
        MetricsCount(name=name, count=count)
        for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def _count_by(events: list[UsageEvent], key_fn: Callable[[UsageEvent], str]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for event in events:
        key = key_fn(event)
        counts[str(key)] += 1
    return dict(counts)


def _rate(part: int, whole: int) -> float | None:
    if whole <= 0:
        return None
    return round(part / whole, 4)


def _average_optional(values: Iterable[int | None]) -> float | None:
    known_values = [float(value) for value in values if value is not None]
    if not known_values:
        return None
    return round(sum(known_values) / len(known_values), 2)


def _sum_optional(values: Iterable[int | None]) -> int | None:
    known_values = [int(value) for value in values if value is not None]
    if not known_values:
        return None
    return sum(known_values)


def _sum_float_optional(values: Iterable[float | None]) -> float | None:
    known_values = [float(value) for value in values if value is not None]
    if not known_values:
        return None
    return round(sum(known_values), 6)
