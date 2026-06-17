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
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.database_connection_service import get_database_connection
from sql_assistant.platform.models import SavedReport, User, WorkspaceRole
from sql_assistant.platform.saved_report_service import (
    DuplicateSavedReportNameError,
    SavedReportRunError,
    create_saved_report,
    delete_saved_report,
    get_saved_report,
    list_saved_reports,
    run_saved_report,
)
from sql_assistant.platform.schemas import (
    SavedReportCreateRequest,
    SavedReportResponse,
    SavedReportRunResponse,
)
from sql_assistant.platform.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["saved reports"])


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
) -> SavedReportResponse:
    """Save an answered question (and its SQL) as a reusable report."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
        connection = get_database_connection(session, workspace, payload.database_connection_id)
        if connection is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Database connection was not found.",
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
    return [to_saved_report_response(report) for report in list_saved_reports(session, workspace)]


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
    report = get_saved_report(session, workspace, saved_report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report was not found.")
    try:
        result = run_saved_report(session, workspace=workspace, settings=settings, report=report)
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
    report = get_saved_report(session, workspace, saved_report_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report was not found.")
    delete_saved_report(session, report)
    create_audit_log(
        session,
        event_type="saved_report.deleted",
        user=current_user,
        workspace=workspace,
        metadata={"saved_report_id": str(saved_report_id)},
    )
    session.commit()
