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
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import Dashboard, User, WorkspaceRole
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.reporting.dashboard_service import (
    DashboardValidationError,
    DuplicateDashboardNameError,
    create_dashboard,
    delete_dashboard,
    get_dashboard,
    list_dashboards,
    update_dashboard,
)
from sql_assistant.platform.schemas import (
    DashboardCreateRequest,
    DashboardItemResponse,
    DashboardResponse,
    DashboardUpdateRequest,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["dashboards"])


def to_dashboard_response(dashboard: Dashboard) -> DashboardResponse:
    """Convert a dashboard ORM model into a public response model."""

    return DashboardResponse(
        id=dashboard.id,
        workspace_id=dashboard.workspace_id,
        name=dashboard.name,
        items=[
            DashboardItemResponse(saved_report_id=item.saved_report_id, position=item.position)
            for item in dashboard.items
        ],
        created_at=dashboard.created_at,
        updated_at=dashboard.updated_at,
    )


@router.post(
    "/{workspace_id}/dashboards",
    response_model=DashboardResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_dashboard_endpoint(
    workspace_id: UUID,
    payload: DashboardCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DashboardResponse:
    """Create a dashboard from an ordered set of saved reports."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
        dashboard = create_dashboard(
            session,
            workspace=workspace,
            user=current_user,
            name=payload.name,
            saved_report_ids=payload.saved_report_ids,
        )
    except (WorkspaceAccessError, WorkspaceRoleError) as error:
        raise_workspace_forbidden_error(error)
    except DuplicateDashboardNameError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except DashboardValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    create_audit_log(
        session,
        event_type="dashboard.created",
        user=current_user,
        workspace=workspace,
        metadata={"dashboard_id": str(dashboard.id), "name": dashboard.name},
    )
    session.commit()
    session.refresh(dashboard)
    return to_dashboard_response(dashboard)


@router.get("/{workspace_id}/dashboards", response_model=list[DashboardResponse])
def list_dashboards_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[DashboardResponse]:
    """List the workspace's dashboards, newest first."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except (WorkspaceAccessError, WorkspaceRoleError) as error:
        raise_workspace_forbidden_error(error)
    return [to_dashboard_response(dashboard) for dashboard in list_dashboards(session, workspace)]


@router.patch("/{workspace_id}/dashboards/{dashboard_id}", response_model=DashboardResponse)
def update_dashboard_endpoint(
    workspace_id: UUID,
    dashboard_id: UUID,
    payload: DashboardUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> DashboardResponse:
    """Rename a dashboard and/or replace its ordered membership."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except (WorkspaceAccessError, WorkspaceRoleError) as error:
        raise_workspace_forbidden_error(error)
    dashboard = get_dashboard(session, workspace, dashboard_id)
    if dashboard is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard was not found."
        )
    try:
        update_dashboard(
            session,
            workspace=workspace,
            dashboard=dashboard,
            name=payload.name,
            saved_report_ids=payload.saved_report_ids,
        )
    except DuplicateDashboardNameError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from error
    except DashboardValidationError as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)
        ) from error
    session.commit()
    session.refresh(dashboard)
    return to_dashboard_response(dashboard)


@router.delete(
    "/{workspace_id}/dashboards/{dashboard_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_dashboard_endpoint(
    workspace_id: UUID,
    dashboard_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete a dashboard (its membership rows cascade away)."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.MEMBER)
    except (WorkspaceAccessError, WorkspaceRoleError) as error:
        raise_workspace_forbidden_error(error)
    dashboard = get_dashboard(session, workspace, dashboard_id)
    if dashboard is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard was not found."
        )
    delete_dashboard(session, dashboard)
    create_audit_log(
        session,
        event_type="dashboard.deleted",
        user=current_user,
        workspace=workspace,
        metadata={"dashboard_id": str(dashboard_id)},
    )
    session.commit()
