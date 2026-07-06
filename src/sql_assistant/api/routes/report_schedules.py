from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.saved_reports import filter_accessible_saved_reports
from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.metadata.database_connection_service import get_database_connection
from sql_assistant.platform.models import (
    ReportSchedule,
    SavedReport,
    User,
    Workspace,
    WorkspaceRole,
)
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.reporting.report_schedule_service import (
    ScheduleValidationError,
    create_report_schedule,
    delete_report_schedule,
    get_report_schedule,
    list_report_schedules,
    set_report_schedule_active,
)
from sql_assistant.platform.reporting.saved_report_service import (
    evaluate_saved_report_policy,
    get_saved_report,
    list_saved_reports,
)
from sql_assistant.platform.schemas import (
    ReportScheduleCreateRequest,
    ReportScheduleResponse,
    ReportScheduleUpdateRequest,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["report schedules"])


def get_accessible_saved_report(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    saved_report_id: UUID,
) -> SavedReport | None:
    """Return a saved report only when its connection is accessible to the user.

    Missing report and restricted-connection report both return ``None`` so
    schedule endpoints fail closed with an indistinguishable 404.
    """

    report = get_saved_report(session, workspace, saved_report_id)
    if report is None:
        return None
    accessible = filter_accessible_saved_reports(
        session,
        user=user,
        workspace=workspace,
        reports=[report],
    )
    return report if accessible else None


def get_accessible_report_schedule(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    schedule_id: UUID,
) -> ReportSchedule | None:
    """Return a schedule only when its report's connection is accessible."""

    schedule = get_report_schedule(session, workspace, schedule_id)
    if schedule is None:
        return None
    report = get_accessible_saved_report(
        session,
        user=user,
        workspace=workspace,
        saved_report_id=schedule.saved_report_id,
    )
    return schedule if report is not None else None


def to_report_schedule_response(schedule: ReportSchedule) -> ReportScheduleResponse:
    """Convert a report schedule ORM model into a public response model."""

    return ReportScheduleResponse(
        id=schedule.id,
        workspace_id=schedule.workspace_id,
        saved_report_id=schedule.saved_report_id,
        frequency=schedule.frequency,
        hour_utc=schedule.hour_utc,
        minute_utc=schedule.minute_utc,
        day_of_week=schedule.day_of_week,
        day_of_month=schedule.day_of_month,
        recipients=list(schedule.recipients_json),
        is_active=schedule.is_active,
        next_run_at=schedule.next_run_at,
        last_run_at=schedule.last_run_at,
        last_status=schedule.last_status,
        last_error=schedule.last_error,
        created_at=schedule.created_at,
        updated_at=schedule.updated_at,
    )


@router.post(
    "/{workspace_id}/report-schedules",
    response_model=ReportScheduleResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_report_schedule_endpoint(
    workspace_id: UUID,
    payload: ReportScheduleCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ReportScheduleResponse:
    """Schedule a recurring emailed digest of a saved report."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
        saved_report = get_accessible_saved_report(
            session,
            user=current_user,
            workspace=workspace,
            saved_report_id=payload.saved_report_id,
        )
        if saved_report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Saved report was not found.",
            )
        # Early UX feedback: refuse to schedule a report the creating user
        # cannot already run under the policy. Run time remains the boundary.
        connection = get_database_connection(
            session, workspace, saved_report.database_connection_id
        )
        if connection is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Database connection was not found.",
            )
        policy_decision = evaluate_saved_report_policy(
            session,
            workspace=workspace,
            database_connection=connection,
            settings=settings,
            sql=saved_report.generated_sql,
            acting_user=current_user,
        )
        if policy_decision.is_denied:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=" ".join(policy_decision.violations)
                or "The report SQL is blocked by the workspace data access policy.",
            )
        schedule = create_report_schedule(
            session,
            workspace=workspace,
            saved_report=saved_report,
            user=current_user,
            frequency=payload.frequency,
            hour_utc=payload.hour_utc,
            minute_utc=payload.minute_utc,
            day_of_week=payload.day_of_week,
            day_of_month=payload.day_of_month,
            recipients=payload.recipients,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    except ScheduleValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    create_audit_log(
        session,
        event_type="report_schedule.created",
        user=current_user,
        workspace=workspace,
        metadata={
            "report_schedule_id": str(schedule.id),
            "saved_report_id": str(schedule.saved_report_id),
        },
    )
    session.commit()
    session.refresh(schedule)
    return to_report_schedule_response(schedule)


@router.get(
    "/{workspace_id}/report-schedules",
    response_model=list[ReportScheduleResponse],
)
def list_report_schedules_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[ReportScheduleResponse]:
    """List the workspace's report schedules, newest first."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    schedules = list_report_schedules(session, workspace)
    accessible_report_ids = {
        report.id
        for report in filter_accessible_saved_reports(
            session,
            user=current_user,
            workspace=workspace,
            reports=list_saved_reports(session, workspace),
        )
    }
    return [
        to_report_schedule_response(schedule)
        for schedule in schedules
        if schedule.saved_report_id in accessible_report_ids
    ]


@router.patch(
    "/{workspace_id}/report-schedules/{schedule_id}",
    response_model=ReportScheduleResponse,
)
def update_report_schedule_endpoint(
    workspace_id: UUID,
    schedule_id: UUID,
    payload: ReportScheduleUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ReportScheduleResponse:
    """Pause or resume a report schedule."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    schedule = get_accessible_report_schedule(
        session,
        user=current_user,
        workspace=workspace,
        schedule_id=schedule_id,
    )
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule was not found.")
    set_report_schedule_active(session, schedule, is_active=payload.is_active)
    create_audit_log(
        session,
        event_type="report_schedule.updated",
        user=current_user,
        workspace=workspace,
        metadata={"report_schedule_id": str(schedule.id), "is_active": payload.is_active},
    )
    session.commit()
    session.refresh(schedule)
    return to_report_schedule_response(schedule)


@router.delete(
    "/{workspace_id}/report-schedules/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_report_schedule_endpoint(
    workspace_id: UUID,
    schedule_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete a report schedule."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    schedule = get_accessible_report_schedule(
        session,
        user=current_user,
        workspace=workspace,
        schedule_id=schedule_id,
    )
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule was not found.")
    delete_report_schedule(session, schedule)
    create_audit_log(
        session,
        event_type="report_schedule.deleted",
        user=current_user,
        workspace=workspace,
        metadata={"report_schedule_id": str(schedule_id)},
    )
    session.commit()
