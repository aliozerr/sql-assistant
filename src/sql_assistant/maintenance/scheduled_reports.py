from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from sql_assistant.auth.email_delivery import send_saved_report_digest_email
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_session_factory
from sql_assistant.platform.metadata.database_connection_service import (
    get_accessible_database_connection,
)
from sql_assistant.platform.models import (
    ReportSchedule,
    SavedReport,
    ScheduleRunStatus,
    User,
    Workspace,
)
from sql_assistant.platform.reporting.report_schedule_service import (
    claim_schedule_run,
    list_due_schedules,
    record_claimed_schedule_run,
)
from sql_assistant.platform.reporting.saved_report_service import run_saved_report
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    require_workspace_access,
)

# Injectable so tests can deliver to a fake mailbox instead of real SMTP.
DigestSender = Callable[..., int]


@dataclass(frozen=True)
class ScheduleDeliveryResult:
    """Outcome of attempting to deliver one due schedule."""

    schedule_id: UUID
    status: ScheduleRunStatus
    recipients_notified: int
    error: str | None


class ScheduledReportAuthorizationError(PermissionError):
    """Raised when a scheduled report's saved actor no longer has access."""


def _resolve_schedule_acting_user(
    session: Session,
    schedule: ReportSchedule,
    report: SavedReport,
) -> User | None:
    """Resolve the user whose data access policy governs a scheduled run.

    Prefers the schedule's creator, then the report's creator; returns ``None``
    when neither still resolves (e.g. the account was deleted), so a rule-bearing
    connection fails closed and the digest is refused instead of leaking.
    """

    for user_id in (schedule.created_by_user_id, report.created_by_user_id):
        if user_id is None:
            continue
        user = session.get(User, user_id)
        if user is not None:
            return user
    return None


def _require_authorized_schedule_actor(
    session: Session,
    *,
    schedule: ReportSchedule,
    report: SavedReport,
    workspace: Workspace,
) -> User:
    """Return the active, currently authorized actor for a scheduled report.

    Schedules execute outside an HTTP request, so they cannot rely on the
    membership and connection checks performed when a schedule is created.
    Reuse the same workspace and non-enumerating connection predicates as the
    interactive API and fail closed before SQL execution or email delivery.
    """

    user = _resolve_schedule_acting_user(session, schedule, report)
    if user is None or not user.is_active:
        raise ScheduledReportAuthorizationError(
            "The scheduled report is no longer authorized."
        )
    try:
        membership = require_workspace_access(session, user, workspace)
    except WorkspaceAccessError as error:
        raise ScheduledReportAuthorizationError(
            "The scheduled report is no longer authorized."
        ) from error

    connection = get_accessible_database_connection(
        session,
        user=user,
        workspace=workspace,
        database_connection_id=report.database_connection_id,
        membership=membership,
    )
    if connection is None:
        raise ScheduledReportAuthorizationError(
            "The scheduled report is no longer authorized."
        )
    return user


def _deliver_schedule(
    session: Session,
    settings: Settings,
    schedule: ReportSchedule,
    *,
    now: datetime,
    send_digest: DigestSender,
) -> int:
    """Re-run the schedule's report and email the digest; return recipients notified.

    The report SQL is re-evaluated against the connection's data access policy
    for the resolved acting user; a denial raises before any email is sent, so
    the schedule is recorded as an error rather than exfiltrating denied data.
    """

    workspace = session.get(Workspace, schedule.workspace_id)
    report = session.get(SavedReport, schedule.saved_report_id)
    if workspace is None or report is None:
        raise RuntimeError("The scheduled report no longer exists.")
    acting_user = _require_authorized_schedule_actor(
        session,
        schedule=schedule,
        report=report,
        workspace=workspace,
    )
    result = run_saved_report(
        session,
        workspace=workspace,
        settings=settings,
        report=report,
        acting_user=acting_user,
    )
    return send_digest(
        settings,
        recipients=list(schedule.recipients_json),
        report_name=report.name,
        question=report.question,
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        generated_at=now,
    )


def run_due_report_schedules(
    session: Session,
    settings: Settings,
    *,
    now: datetime | None = None,
    send_digest: DigestSender = send_saved_report_digest_email,
) -> list[ScheduleDeliveryResult]:
    """Deliver every due schedule, committing and advancing each independently."""

    resolved_now = now or datetime.now(UTC)
    results: list[ScheduleDeliveryResult] = []
    for schedule in list_due_schedules(session, now=resolved_now):
        schedule_id = schedule.id
        scheduled_for = schedule.next_run_at
        if not claim_schedule_run(
            session,
            schedule,
            scheduled_for=scheduled_for,
            now=resolved_now,
        ):
            session.rollback()
            continue
        # Commit the compare-and-swap before executing SQL or sending email.
        # A concurrent runner with the same stale slot will now fail its claim.
        session.commit()
        try:
            notified = _deliver_schedule(
                session,
                settings,
                schedule,
                now=resolved_now,
                send_digest=send_digest,
            )
        except Exception as error:
            # One failing schedule (deleted report, query error, policy denial,
            # SMTP outage) must not block the rest of the batch. A data access
            # policy denial raises before send_digest runs, so no email leaves.
            record_claimed_schedule_run(
                session,
                schedule,
                status=ScheduleRunStatus.ERROR,
                error=str(error),
            )
            session.commit()
            results.append(
                ScheduleDeliveryResult(
                    schedule_id=schedule_id,
                    status=ScheduleRunStatus.ERROR,
                    recipients_notified=0,
                    error=str(error),
                )
            )
            continue
        record_claimed_schedule_run(
            session,
            schedule,
            status=ScheduleRunStatus.SUCCESS,
            error=None,
        )
        session.commit()
        results.append(
            ScheduleDeliveryResult(
                schedule_id=schedule_id,
                status=ScheduleRunStatus.SUCCESS,
                recipients_notified=notified,
                error=None,
            )
        )
    return results


def main(argv: Sequence[str] | None = None) -> None:
    """Deliver all scheduled reports whose next run time has passed."""

    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Deliver due SQL Assistant scheduled report digests."
    )
    parser.parse_args(argv)

    with get_session_factory()() as session:
        results = run_due_report_schedules(session, settings)

    succeeded = sum(1 for result in results if result.status is ScheduleRunStatus.SUCCESS)
    failed = sum(1 for result in results if result.status is ScheduleRunStatus.ERROR)
    print(
        json.dumps(
            {"processed": len(results), "succeeded": succeeded, "failed": failed},
            sort_keys=True,
        )
    )
