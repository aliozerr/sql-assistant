from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import SupportsFloat, SupportsInt, cast

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import UsageEvent, UsageEventStatus, Workspace


@dataclass(frozen=True)
class MetricsTotals:
    """Workspace-wide aggregate metrics derived from usage events."""

    event_count: int
    succeeded_count: int
    failed_count: int
    skipped_count: int
    success_rate: float | None
    average_duration_ms: float | None
    p50_duration_ms: float | None
    p95_duration_ms: float | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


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
    p50_duration_ms: float | None
    p95_duration_ms: float | None
    total_tokens: int | None


@dataclass(frozen=True)
class MetricsModelSummary:
    """Aggregate metrics for one provider/model pairing."""

    provider_type: str | None
    model: str | None
    event_count: int
    average_duration_ms: float | None
    p50_duration_ms: float | None
    p95_duration_ms: float | None
    total_tokens: int | None


@dataclass(frozen=True)
class MetricsDailyUsage:
    """Aggregate usage metrics for one calendar day."""

    date: date
    event_count: int
    average_duration_ms: float | None
    total_tokens: int | None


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

    status_counts = _workspace_status_counts(session, workspace)
    operation_counts = _workspace_operation_counts(session, workspace)
    duration_breakdowns = _workspace_duration_breakdowns(session, workspace)
    return WorkspaceMetricsSummary(
        totals=_workspace_totals(
            session,
            workspace,
            status_counts,
            duration_breakdowns=duration_breakdowns,
        ),
        status_counts=_counts_to_list(status_counts),
        operation_counts=_counts_to_list(operation_counts),
        operation_summaries=_workspace_operation_summaries(
            session,
            workspace,
            duration_breakdowns=duration_breakdowns,
        ),
        model_summaries=_workspace_model_summaries(
            session,
            workspace,
            duration_breakdowns=duration_breakdowns,
        ),
        daily_usage=_workspace_daily_usage(session, workspace),
    )


def _workspace_totals(
    session: Session,
    workspace: Workspace,
    status_counts: dict[str, int],
    *,
    duration_breakdowns: dict[str, object],
) -> MetricsTotals:
    statement = select(
        func.count(UsageEvent.id),
        func.avg(UsageEvent.duration_ms),
        func.sum(UsageEvent.input_tokens),
        func.sum(UsageEvent.output_tokens),
        func.sum(UsageEvent.total_tokens),
    ).where(UsageEvent.workspace_id == workspace.id)
    event_count, average_duration_ms, input_tokens, output_tokens, total_tokens = (
        session.execute(statement).one()
    )
    succeeded_count = status_counts.get("succeeded", 0)
    total_durations = cast(list[int], duration_breakdowns["total"])
    return MetricsTotals(
        event_count=int(event_count or 0),
        succeeded_count=succeeded_count,
        failed_count=status_counts.get("failed", 0),
        skipped_count=status_counts.get("skipped", 0),
        success_rate=_rate(succeeded_count, int(event_count or 0)),
        average_duration_ms=_rounded_optional_float(average_duration_ms),
        p50_duration_ms=_percentile(total_durations, 0.50),
        p95_duration_ms=_percentile(total_durations, 0.95),
        input_tokens=_optional_int(input_tokens),
        output_tokens=_optional_int(output_tokens),
        total_tokens=_optional_int(total_tokens),
    )


def _workspace_status_counts(session: Session, workspace: Workspace) -> dict[str, int]:
    statement = (
        select(UsageEvent.status, func.count(UsageEvent.id))
        .where(UsageEvent.workspace_id == workspace.id)
        .group_by(UsageEvent.status)
    )
    return {
        _enum_or_string(status): int(count)
        for status, count in session.execute(statement).all()
    }


def _workspace_operation_counts(session: Session, workspace: Workspace) -> dict[str, int]:
    statement = (
        select(UsageEvent.operation_type, func.count(UsageEvent.id))
        .where(UsageEvent.workspace_id == workspace.id)
        .group_by(UsageEvent.operation_type)
    )
    return {
        _enum_or_string(operation_type): int(count)
        for operation_type, count in session.execute(statement).all()
    }


def _workspace_operation_summaries(
    session: Session,
    workspace: Workspace,
    *,
    duration_breakdowns: dict[str, object],
) -> list[MetricsOperationSummary]:
    operation_durations = cast(dict[str, list[int]], duration_breakdowns["operation"])
    statement = (
        select(
            UsageEvent.operation_type,
            func.count(UsageEvent.id),
            func.coalesce(
                func.sum(
                    case((UsageEvent.status == UsageEventStatus.SUCCEEDED, 1), else_=0)
                ),
                0,
            ),
            func.coalesce(
                func.sum(case((UsageEvent.status == UsageEventStatus.FAILED, 1), else_=0)),
                0,
            ),
            func.coalesce(
                func.sum(case((UsageEvent.status == UsageEventStatus.SKIPPED, 1), else_=0)),
                0,
            ),
            func.avg(UsageEvent.duration_ms),
            func.sum(UsageEvent.total_tokens),
        )
        .where(UsageEvent.workspace_id == workspace.id)
        .group_by(UsageEvent.operation_type)
    )
    summaries = [
        MetricsOperationSummary(
            operation_type=_enum_or_string(operation_type),
            event_count=int(event_count),
            succeeded_count=int(succeeded_count),
            failed_count=int(failed_count),
            skipped_count=int(skipped_count),
            average_duration_ms=_rounded_optional_float(average_duration_ms),
            p50_duration_ms=_percentile(
                operation_durations.get(_enum_or_string(operation_type), []),
                0.50,
            ),
            p95_duration_ms=_percentile(
                operation_durations.get(_enum_or_string(operation_type), []),
                0.95,
            ),
            total_tokens=_optional_int(total_tokens),
        )
        for (
            operation_type,
            event_count,
            succeeded_count,
            failed_count,
            skipped_count,
            average_duration_ms,
            total_tokens,
        ) in session.execute(statement).all()
    ]
    return sorted(summaries, key=lambda summary: (-summary.event_count, summary.operation_type))


def _workspace_model_summaries(
    session: Session,
    workspace: Workspace,
    *,
    duration_breakdowns: dict[str, object],
) -> list[MetricsModelSummary]:
    model_durations = cast(
        dict[tuple[str | None, str | None], list[int]],
        duration_breakdowns["model"],
    )
    provider_type_expression = UsageEvent.metadata_json["provider_type"].as_string()
    statement = (
        select(
            provider_type_expression,
            UsageEvent.model,
            func.count(UsageEvent.id),
            func.avg(UsageEvent.duration_ms),
            func.sum(UsageEvent.total_tokens),
        )
        .where(UsageEvent.workspace_id == workspace.id)
        .group_by(provider_type_expression, UsageEvent.model)
    )
    summaries = [
        MetricsModelSummary(
            provider_type=provider_type if isinstance(provider_type, str) else None,
            model=model,
            event_count=int(event_count),
            average_duration_ms=_rounded_optional_float(average_duration_ms),
            p50_duration_ms=_percentile(
                model_durations.get(
                    (provider_type if isinstance(provider_type, str) else None, model),
                    [],
                ),
                0.50,
            ),
            p95_duration_ms=_percentile(
                model_durations.get(
                    (provider_type if isinstance(provider_type, str) else None, model),
                    [],
                ),
                0.95,
            ),
            total_tokens=_optional_int(total_tokens),
        )
        for provider_type, model, event_count, average_duration_ms, total_tokens in session.execute(
            statement
        ).all()
    ]
    return sorted(
        summaries,
        key=lambda summary: (
            -summary.event_count,
            summary.provider_type or "",
            summary.model or "",
        ),
    )


def _workspace_daily_usage(session: Session, workspace: Workspace) -> list[MetricsDailyUsage]:
    usage_date_expression = func.date(UsageEvent.created_at)
    statement = (
        select(
            usage_date_expression,
            func.count(UsageEvent.id),
            func.avg(UsageEvent.duration_ms),
            func.sum(UsageEvent.total_tokens),
        )
        .where(UsageEvent.workspace_id == workspace.id)
        .group_by(usage_date_expression)
    )
    summaries = [
        MetricsDailyUsage(
            date=_coerce_date(usage_date),
            event_count=int(event_count),
            average_duration_ms=_rounded_optional_float(average_duration_ms),
            total_tokens=_optional_int(total_tokens),
        )
        for usage_date, event_count, average_duration_ms, total_tokens in session.execute(
            statement
        ).all()
    ]
    return sorted(summaries, key=lambda summary: summary.date)


def _workspace_duration_breakdowns(
    session: Session,
    workspace: Workspace,
) -> dict[str, object]:
    provider_type_expression = UsageEvent.metadata_json["provider_type"].as_string()
    statement = select(
        UsageEvent.operation_type,
        provider_type_expression,
        UsageEvent.model,
        UsageEvent.duration_ms,
    ).where(
        UsageEvent.workspace_id == workspace.id,
        UsageEvent.duration_ms.is_not(None),
    )
    total: list[int] = []
    operation: dict[str, list[int]] = {}
    model: dict[tuple[str | None, str | None], list[int]] = {}
    for operation_type, provider_type, model_name, duration_ms in session.execute(
        statement
    ).all():
        duration = _optional_int(duration_ms)
        if duration is None:
            continue
        total.append(duration)
        operation_key = _enum_or_string(operation_type)
        operation.setdefault(operation_key, []).append(duration)
        model_key = (
            provider_type if isinstance(provider_type, str) else None,
            model_name,
        )
        model.setdefault(model_key, []).append(duration)
    return {
        "total": total,
        "operation": operation,
        "model": model,
    }


def _counts_to_list(counts: dict[str, int]) -> list[MetricsCount]:
    return [
        MetricsCount(name=name, count=count)
        for name, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def _rate(part: int, whole: int) -> float | None:
    if whole <= 0:
        return None
    return round(part / whole, 4)


def _rounded_optional_float(value: object) -> float | None:
    if value is None:
        return None
    return round(float(cast(SupportsFloat, value)), 2)


def _percentile(values: list[int], percentile: float) -> float | None:
    if not values:
        return None
    sorted_values = sorted(values)
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    rank = (len(sorted_values) - 1) * percentile
    lower_index = int(rank)
    upper_index = min(lower_index + 1, len(sorted_values) - 1)
    weight = rank - lower_index
    return round(
        sorted_values[lower_index] * (1 - weight)
        + sorted_values[upper_index] * weight,
        2,
    )


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    return int(cast(SupportsInt, value))


def _enum_or_string(value: object) -> str:
    if hasattr(value, "value"):
        return str(value.value)
    return str(value)


def _coerce_date(value: object) -> date:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date.fromisoformat(value)
    raise TypeError("Usage date aggregate must be a date or ISO date string.")
