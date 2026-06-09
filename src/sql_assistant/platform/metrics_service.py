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
    total_tokens: int | None


@dataclass(frozen=True)
class MetricsModelSummary:
    """Aggregate metrics for one provider/model pairing."""

    provider_type: str | None
    model: str | None
    event_count: int
    average_duration_ms: float | None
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
    return WorkspaceMetricsSummary(
        totals=_workspace_totals(session, workspace, status_counts),
        status_counts=_counts_to_list(status_counts),
        operation_counts=_counts_to_list(operation_counts),
        operation_summaries=_workspace_operation_summaries(session, workspace),
        model_summaries=_workspace_model_summaries(session, workspace),
        daily_usage=_workspace_daily_usage(session, workspace),
    )


def _workspace_totals(
    session: Session,
    workspace: Workspace,
    status_counts: dict[str, int],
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
    return MetricsTotals(
        event_count=int(event_count or 0),
        succeeded_count=succeeded_count,
        failed_count=status_counts.get("failed", 0),
        skipped_count=status_counts.get("skipped", 0),
        success_rate=_rate(succeeded_count, int(event_count or 0)),
        average_duration_ms=_rounded_optional_float(average_duration_ms),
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
) -> list[MetricsOperationSummary]:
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
) -> list[MetricsModelSummary]:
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
