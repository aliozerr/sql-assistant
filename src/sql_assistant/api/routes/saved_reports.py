from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.metadata.database_connection_service import (
    filter_accessible_connection_ids,
    get_accessible_database_connection,
)
from sql_assistant.platform.models import SavedReport, User, Workspace, WorkspaceRole
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.reporting.saved_report_service import (
    DuplicateSavedReportNameError,
    SavedReportPolicyError,
    SavedReportRunError,
    create_saved_report,
    delete_saved_report,
    evaluate_saved_report_policy,
    get_saved_report,
    list_saved_reports,
    run_saved_report,
)
from sql_assistant.platform.schemas import (
    SavedReportCreateRequest,
    SavedReportResponse,
    SavedReportRunResponse,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["saved reports"])


def filter_accessible_saved_reports(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    reports: list[SavedReport],
) -> list[SavedReport]:
    """Keep only reports whose database connection the user may access.

    A saved report carries the generated SQL for its connection, so reports on
    restricted connections are hidden from non-granted members exactly like the
    connections themselves.
    """

    accessible_ids = filter_accessible_connection_ids(
        session,
        user=user,
        workspace=workspace,
        connection_ids={report.database_connection_id for report in reports},
    )
    return [report for report in reports if report.database_connection_id in accessible_ids]


def get_accessible_saved_report_or_404(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    saved_report_id: UUID,
) -> SavedReport:
    """Return a saved report or raise 404, hiding restricted-connection reports.

    Missing report and inaccessible report are indistinguishable (both 404), so
    a restricted connection never leaks through its reports.
    """

    report = get_saved_report(session, workspace, saved_report_id)
    if report is not None:
        accessible_ids = filter_accessible_connection_ids(
            session,
            user=user,
            workspace=workspace,
            connection_ids={report.database_connection_id},
        )
        if report.database_connection_id not in accessible_ids:
            report = None
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report was not found.")
    return report


def to_saved_report_response(report: SavedReport) -> SavedReportResponse:
    """Convert a saved report ORM model into a public response model."""

    return SavedReportResponse(
        id=report.id,
        workspace_id=report.workspace_id,
        name=report.name,
        question=report.question,
        database_connection_id=report.database_connection_id,
        generated_sql=report.generated_sql,
        sql_hash=report.sql_hash,
        visualization=report.visualization_json,
        created_at=report.created_at,
        updated_at=report.updated_at,
    )


@router.post(
    "/{workspace_id}/saved-reports",
    response_model=SavedReportResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_saved_report_endpoint(
    workspace_id: UUID,
    payload: SavedReportCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SavedReportResponse:
    """Save an answered question (and its SQL) as a reusable report."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
        connection = get_accessible_database_connection(
            session,
            user=current_user,
            workspace=workspace,
            database_connection_id=payload.database_connection_id,
        )
        if connection is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Database connection was not found.",
            )
        # Early UX feedback: block obviously policy-violating SQL at creation.
        # Run time stays the security boundary (rules can change afterward).
        policy_decision = evaluate_saved_report_policy(
            session,
            workspace=workspace,
            database_connection=connection,
            settings=settings,
            sql=payload.generated_sql,
            acting_user=current_user,
        )
        if policy_decision.is_denied:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=" ".join(policy_decision.violations)
                or "The report SQL is blocked by the workspace data access policy.",
            )
        report = create_saved_report(
            session,
            workspace=workspace,
            user=current_user,
            name=payload.name,
            question=payload.question,
            database_connection=connection,
            generated_sql=payload.generated_sql,
            sql_hash=payload.sql_hash,
            visualization=payload.visualization,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    except DuplicateSavedReportNameError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    create_audit_log(
        session,
        event_type="saved_report.created",
        user=current_user,
        workspace=workspace,
        metadata={"saved_report_id": str(report.id), "name": report.name},
    )
    session.commit()
    session.refresh(report)
    return to_saved_report_response(report)


@router.get(
    "/{workspace_id}/saved-reports",
    response_model=list[SavedReportResponse],
)
def list_saved_reports_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[SavedReportResponse]:
    """List the workspace's saved reports, newest first."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    reports = filter_accessible_saved_reports(
        session,
        user=current_user,
        workspace=workspace,
        reports=list_saved_reports(session, workspace),
    )
    return [to_saved_report_response(report) for report in reports]


@router.post(
    "/{workspace_id}/saved-reports/{saved_report_id}/run",
    response_model=SavedReportRunResponse,
)
def run_saved_report_endpoint(
    workspace_id: UUID,
    saved_report_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> SavedReportRunResponse:
    """Re-run a saved report's stored SQL and return fresh results."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    report = get_accessible_saved_report_or_404(
        session,
        user=current_user,
        workspace=workspace,
        saved_report_id=saved_report_id,
    )
    try:
        result = run_saved_report(
            session,
            workspace=workspace,
            settings=settings,
            report=report,
            acting_user=current_user,
        )
    except SavedReportPolicyError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)
        ) from error
    except SavedReportRunError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    return SavedReportRunResponse(
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        duration_ms=result.duration_ms,
    )


@router.delete(
    "/{workspace_id}/saved-reports/{saved_report_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_saved_report_endpoint(
    workspace_id: UUID,
    saved_report_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete a saved report."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    report = get_accessible_saved_report_or_404(
        session,
        user=current_user,
        workspace=workspace,
        saved_report_id=saved_report_id,
    )
    delete_saved_report(session, report)
    create_audit_log(
        session,
        event_type="saved_report.deleted",
        user=current_user,
        workspace=workspace,
        metadata={"saved_report_id": str(saved_report_id)},
    )
    session.commit()
