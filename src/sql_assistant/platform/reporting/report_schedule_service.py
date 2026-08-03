from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ReportSchedule,
    SavedReport,
    ScheduleFrequency,
    ScheduleRunStatus,
    User,
    Workspace,
)

# A schedule can fan a digest out to at most this many recipients, keeping a
# single delivery bounded and discouraging the feature from becoming a mailer.
MAX_SCHEDULE_RECIPIENTS = 10
# Day-of-month is capped so a schedule never skips short months (e.g. day 30 in
# February); the 28th is the last day present in every month.
MAX_DAY_OF_MONTH = 28
# Schedules fire on quarter-hour boundaries, matching how often the runner cron
# is expected to wake; anything finer would never be delivered on time.
ALLOWED_MINUTES = (0, 15, 30, 45)
INTERRUPTED_DELIVERY_ERROR = "Delivery was claimed but did not complete."


class ScheduleValidationError(ValueError):
    """Raised when scheduling parameters are inconsistent or invalid."""


def normalize_schedule_recipients(recipients: list[str]) -> list[str]:
    """Trim, de-duplicate, and lightly validate recipient email addresses."""

    normalized: list[str] = []
    for raw in recipients:
        email = raw.strip()
        if not email:
            continue
        if "@" not in email or email.startswith("@") or email.endswith("@"):
            raise ScheduleValidationError(f"'{email}' is not a valid email address.")
        if email not in normalized:
            normalized.append(email)
    if not normalized:
        raise ScheduleValidationError("At least one recipient email is required.")
    if len(normalized) > MAX_SCHEDULE_RECIPIENTS:
        raise ScheduleValidationError(
            f"A schedule can have at most {MAX_SCHEDULE_RECIPIENTS} recipients."
        )
    return normalized


def validate_schedule_fields(
    *,
    frequency: ScheduleFrequency,
    hour_utc: int,
    minute_utc: int = 0,
    day_of_week: int | None,
    day_of_month: int | None,
    recipients: list[str],
) -> list[str]:
    """Validate scheduling parameters and return the normalized recipients."""

    if not 0 <= hour_utc <= 23:
        raise ScheduleValidationError("Hour must be between 0 and 23 (UTC).")
    if minute_utc not in ALLOWED_MINUTES:
        raise ScheduleValidationError("Minute must be one of 0, 15, 30, or 45.")
    if frequency is ScheduleFrequency.WEEKLY:
        if day_of_week is None:
            raise ScheduleValidationError("Weekly schedules require a day of the week.")
        if not 0 <= day_of_week <= 6:
            raise ScheduleValidationError("Day of week must be between 0 (Monday) and 6 (Sunday).")
    if frequency is ScheduleFrequency.MONTHLY:
        if day_of_month is None:
            raise ScheduleValidationError("Monthly schedules require a day of the month.")
        if not 1 <= day_of_month <= MAX_DAY_OF_MONTH:
            raise ScheduleValidationError(
                f"Day of month must be between 1 and {MAX_DAY_OF_MONTH}."
            )
    return normalize_schedule_recipients(recipients)


def _add_one_month(value: datetime, day_of_month: int) -> datetime:
    """Return ``value`` advanced by one calendar month, clamped to a safe day."""

    year = value.year + (1 if value.month == 12 else 0)
    month = 1 if value.month == 12 else value.month + 1
    return value.replace(year=year, month=month, day=min(day_of_month, MAX_DAY_OF_MONTH))


def compute_next_run_at(
    *,
    frequency: ScheduleFrequency,
    hour_utc: int,
    minute_utc: int = 0,
    day_of_week: int | None,
    day_of_month: int | None,
    now: datetime,
) -> datetime:
    """Return the next UTC datetime (strictly after ``now``) the schedule fires."""

    reference = now.astimezone(UTC)
    candidate = reference.replace(hour=hour_utc, minute=minute_utc, second=0, microsecond=0)

    if frequency is ScheduleFrequency.DAILY:
        if candidate <= reference:
            candidate += timedelta(days=1)
        return candidate

    if frequency is ScheduleFrequency.WEEKLY:
        target = day_of_week if day_of_week is not None else 0
        candidate += timedelta(days=(target - candidate.weekday()) % 7)
        if candidate <= reference:
            candidate += timedelta(days=7)
        return candidate

    target_day = day_of_month if day_of_month is not None else 1
    candidate = candidate.replace(day=min(target_day, MAX_DAY_OF_MONTH))
    while candidate <= reference:
        candidate = _add_one_month(candidate, target_day)
    return candidate


def list_report_schedules(session: Session, workspace: Workspace) -> list[ReportSchedule]:
    statement = (
        select(ReportSchedule)
        .where(ReportSchedule.workspace_id == workspace.id)
        .order_by(ReportSchedule.created_at.desc())
    )
    return list(session.scalars(statement).all())


def get_report_schedule(
    session: Session, workspace: Workspace, schedule_id: UUID
) -> ReportSchedule | None:
    statement = select(ReportSchedule).where(
        ReportSchedule.id == schedule_id,
        ReportSchedule.workspace_id == workspace.id,
    )
    return session.scalars(statement).first()


def create_report_schedule(
    session: Session,
    *,
    workspace: Workspace,
    saved_report: SavedReport,
    user: User,
    frequency: ScheduleFrequency,
    hour_utc: int,
    minute_utc: int = 0,
    day_of_week: int | None,
    day_of_month: int | None,
    recipients: list[str],
    now: datetime | None = None,
) -> ReportSchedule:
    """Create an active schedule that emails a saved report on a recurring cadence."""

    resolved_now = now or datetime.now(UTC)
    normalized_recipients = validate_schedule_fields(
        frequency=frequency,
        hour_utc=hour_utc,
        minute_utc=minute_utc,
        day_of_week=day_of_week,
        day_of_month=day_of_month,
        recipients=recipients,
    )
    schedule = ReportSchedule(
        workspace_id=workspace.id,
        saved_report_id=saved_report.id,
        created_by_user_id=user.id,
        frequency=frequency,
        hour_utc=hour_utc,
        minute_utc=minute_utc,
        day_of_week=day_of_week if frequency is ScheduleFrequency.WEEKLY else None,
        day_of_month=day_of_month if frequency is ScheduleFrequency.MONTHLY else None,
        recipients_json=normalized_recipients,
        is_active=True,
        next_run_at=compute_next_run_at(
            frequency=frequency,
            hour_utc=hour_utc,
            minute_utc=minute_utc,
            day_of_week=day_of_week,
            day_of_month=day_of_month,
            now=resolved_now,
        ),
    )
    session.add(schedule)
    session.flush()
    return schedule


def set_report_schedule_active(
    session: Session,
    schedule: ReportSchedule,
    *,
    is_active: bool,
    now: datetime | None = None,
) -> ReportSchedule:
    """Pause or resume a schedule, recomputing the next run when resuming."""

    resolved_now = now or datetime.now(UTC)
    schedule.is_active = is_active
    if is_active:
        schedule.next_run_at = compute_next_run_at(
            frequency=schedule.frequency,
            hour_utc=schedule.hour_utc,
            minute_utc=schedule.minute_utc,
            day_of_week=schedule.day_of_week,
            day_of_month=schedule.day_of_month,
            now=resolved_now,
        )
    session.flush()
    return schedule


def delete_report_schedule(session: Session, schedule: ReportSchedule) -> None:
    session.delete(schedule)
    session.flush()


def list_due_schedules(session: Session, *, now: datetime) -> list[ReportSchedule]:
    """Return active schedules whose next run time has passed, oldest first."""

    statement = (
        select(ReportSchedule)
        .where(
            ReportSchedule.is_active.is_(True),
            ReportSchedule.next_run_at <= now,
        )
        .order_by(ReportSchedule.next_run_at)
    )
    return list(session.scalars(statement).all())


def claim_schedule_run(
    session: Session,
    schedule: ReportSchedule,
    *,
    scheduled_for: datetime,
    now: datetime,
) -> bool:
    """Atomically claim and advance one due slot before external side effects.

    The compare-and-swap on ``next_run_at`` lets only one concurrent runner
    claim a particular scheduled slot. Advancing before query/email delivery
    makes retries at-most-once: an interrupted worker may miss this slot, but a
    second worker cannot send the same sensitive digest again.
    """

    next_run_at = compute_next_run_at(
        frequency=schedule.frequency,
        hour_utc=schedule.hour_utc,
        minute_utc=schedule.minute_utc,
        day_of_week=schedule.day_of_week,
        day_of_month=schedule.day_of_month,
        now=now,
    )
    result = cast(
        CursorResult[Any],
        session.execute(
            update(ReportSchedule)
            .where(
                ReportSchedule.id == schedule.id,
                ReportSchedule.is_active.is_(True),
                ReportSchedule.next_run_at == scheduled_for,
                ReportSchedule.next_run_at <= now,
            )
            .values(
                next_run_at=next_run_at,
                last_run_at=now,
                last_status=ScheduleRunStatus.ERROR,
                last_error=INTERRUPTED_DELIVERY_ERROR,
            )
            .execution_options(synchronize_session=False)
        ),
    )
    if result.rowcount != 1:
        session.expire(schedule)
        return False
    session.refresh(schedule)
    return True


def record_claimed_schedule_run(
    session: Session,
    schedule: ReportSchedule,
    *,
    status: ScheduleRunStatus,
    error: str | None,
) -> ReportSchedule:
    """Record the outcome of a slot that was already advanced by its claim."""

    schedule.last_status = status
    schedule.last_error = error[:500] if error else None
    session.flush()
    return schedule


def record_schedule_run(
    session: Session,
    schedule: ReportSchedule,
    *,
    status: ScheduleRunStatus,
    error: str | None,
    now: datetime,
) -> ReportSchedule:
    """Record a delivery outcome and advance the schedule to its next slot."""

    schedule.last_run_at = now
    schedule.last_status = status
    schedule.last_error = error[:500] if error else None
    schedule.next_run_at = compute_next_run_at(
        frequency=schedule.frequency,
        hour_utc=schedule.hour_utc,
        minute_utc=schedule.minute_utc,
        day_of_week=schedule.day_of_week,
        day_of_month=schedule.day_of_month,
        now=now,
    )
    session.flush()
    return schedule
