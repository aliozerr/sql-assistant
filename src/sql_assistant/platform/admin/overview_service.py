from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    DatabaseConnection,
    LLMProviderConnection,
    ProductSignal,
    ProductSignalType,
    UsageEvent,
    UsageEventStatus,
    User,
    Workspace,
)

DEFAULT_USAGE_WINDOW_DAYS = 30
DEFAULT_OPERATION_WINDOW_DAYS = 7
DEFAULT_SIGNAL_WINDOW_DAYS = 30


@dataclass(frozen=True)
class PlatformOverviewTotals:
    """Cross-tenant entity counts for the platform overview."""

    user_count: int
    active_user_count: int
    workspace_count: int
    database_connection_count: int
    llm_connection_count: int


@dataclass(frozen=True)
class PlatformDailyUsage:
    """One calendar day's platform-wide usage aggregates."""

    date: date
    call_count: int
    input_tokens: int
    output_tokens: int
    error_count: int


@dataclass(frozen=True)
class PlatformOperationCount:
    """Count of usage events for one operation type in the recent window."""

    operation_type: str
    count: int


@dataclass(frozen=True)
class PlatformSignalCount:
    """Count of product-improvement signals for one signal type in the window."""

    signal_type: str
    count: int


@dataclass(frozen=True)
class PlatformOverview:
    """Secretless platform overview: counts plus recent usage aggregates."""

    totals: PlatformOverviewTotals
    usage_window_days: int
    daily_usage: list[PlatformDailyUsage]
    operation_window_days: int
    operation_breakdown: list[PlatformOperationCount]
    signal_window_days: int
    signal_breakdown: list[PlatformSignalCount]


def get_platform_overview(
    session: Session,
    *,
    now: datetime | None = None,
    usage_window_days: int = DEFAULT_USAGE_WINDOW_DAYS,
    operation_window_days: int = DEFAULT_OPERATION_WINDOW_DAYS,
    signal_window_days: int = DEFAULT_SIGNAL_WINDOW_DAYS,
) -> PlatformOverview:
    """Return counts plus a dense recent usage time series for the platform."""

    resolved_now = now or datetime.now(UTC)
    return PlatformOverview(
        totals=_platform_totals(session),
        usage_window_days=usage_window_days,
        daily_usage=_platform_daily_usage(
            session,
            now=resolved_now,
            window_days=usage_window_days,
        ),
        operation_window_days=operation_window_days,
        operation_breakdown=_platform_operation_breakdown(
            session,
            now=resolved_now,
            window_days=operation_window_days,
        ),
        signal_window_days=signal_window_days,
        signal_breakdown=_platform_signal_breakdown(
            session,
            now=resolved_now,
            window_days=signal_window_days,
        ),
    )


def _platform_signal_breakdown(
    session: Session,
    *,
    now: datetime,
    window_days: int,
) -> list[PlatformSignalCount]:
    """Return counts of each product-signal type in the recent window.

    Every :class:`~sql_assistant.platform.models.ProductSignalType` value
    appears exactly once — zero-fill so the console can render a stable set of
    columns instead of hiding untriggered signal types.
    """

    cutoff = now - timedelta(days=max(1, window_days))
    statement = (
        select(ProductSignal.signal_type, func.count(ProductSignal.id))
        .where(ProductSignal.created_at >= cutoff)
        .group_by(ProductSignal.signal_type)
    )
    by_type = {
        _enum_or_string(signal_type): int(count)
        for signal_type, count in session.execute(statement).all()
    }
    counts = [
        PlatformSignalCount(
            signal_type=signal_type.value,
            count=by_type.get(signal_type.value, 0),
        )
        for signal_type in ProductSignalType
    ]
    return sorted(counts, key=lambda item: (-item.count, item.signal_type))


def _platform_totals(session: Session) -> PlatformOverviewTotals:
    user_count = _scalar_count(session, select(func.count(User.id)))
    active_user_count = _scalar_count(
        session,
        select(func.count(User.id)).where(User.is_active.is_(True)),
    )
    workspace_count = _scalar_count(session, select(func.count(Workspace.id)))
    database_connection_count = _scalar_count(
        session,
        select(func.count(DatabaseConnection.id)),
    )
    llm_connection_count = _scalar_count(
        session,
        select(func.count(LLMProviderConnection.id)),
    )
    return PlatformOverviewTotals(
        user_count=user_count,
        active_user_count=active_user_count,
        workspace_count=workspace_count,
        database_connection_count=database_connection_count,
        llm_connection_count=llm_connection_count,
    )


def _platform_daily_usage(
    session: Session,
    *,
    now: datetime,
    window_days: int,
) -> list[PlatformDailyUsage]:
    """Return a dense (zero-filled) daily usage series for the recent window."""

    span = max(1, window_days)
    end_day = now.date()
    start_day = end_day - timedelta(days=span - 1)
    start_dt = datetime.combine(start_day, datetime.min.time(), tzinfo=UTC)

    usage_date_expression = func.date(UsageEvent.created_at)
    statement = (
        select(
            usage_date_expression,
            func.count(UsageEvent.id),
            func.coalesce(func.sum(UsageEvent.input_tokens), 0),
            func.coalesce(func.sum(UsageEvent.output_tokens), 0),
            func.coalesce(
                func.sum(case((UsageEvent.status == UsageEventStatus.FAILED, 1), else_=0)),
                0,
            ),
        )
        .where(UsageEvent.created_at >= start_dt)
        .group_by(usage_date_expression)
    )
    by_day = {
        _coerce_date(usage_date): PlatformDailyUsage(
            date=_coerce_date(usage_date),
            call_count=int(call_count),
            input_tokens=int(input_tokens),
            output_tokens=int(output_tokens),
            error_count=int(error_count),
        )
        for usage_date, call_count, input_tokens, output_tokens, error_count in session.execute(
            statement
        ).all()
    }
    dense: list[PlatformDailyUsage] = []
    for offset in range(span):
        day = start_day + timedelta(days=offset)
        dense.append(
            by_day.get(
                day,
                PlatformDailyUsage(
                    date=day,
                    call_count=0,
                    input_tokens=0,
                    output_tokens=0,
                    error_count=0,
                ),
            )
        )
    return dense


def _platform_operation_breakdown(
    session: Session,
    *,
    now: datetime,
    window_days: int,
) -> list[PlatformOperationCount]:
    cutoff = now - timedelta(days=max(1, window_days))
    statement = (
        select(UsageEvent.operation_type, func.count(UsageEvent.id))
        .where(UsageEvent.created_at >= cutoff)
        .group_by(UsageEvent.operation_type)
    )
    counts = [
        PlatformOperationCount(
            operation_type=_enum_or_string(operation_type),
            count=int(count),
        )
        for operation_type, count in session.execute(statement).all()
    ]
    return sorted(counts, key=lambda item: (-item.count, item.operation_type))


def _scalar_count(session: Session, statement: Select[tuple[int]]) -> int:
    return int(session.scalar(statement) or 0)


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
