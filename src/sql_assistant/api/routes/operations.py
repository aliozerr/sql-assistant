from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import MaintenanceRun, User, Workspace, WorkspaceRole
from sql_assistant.platform.observability.operational_status_service import (
    WorkspaceOperationalStatus,
    get_workspace_operational_status,
)
from sql_assistant.platform.schemas import (
    MaintenanceRunStatusResponse,
    WorkspaceOperationalStatusResponse,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["operations"])


def to_maintenance_run_status_response(
    maintenance_run: MaintenanceRun,
) -> MaintenanceRunStatusResponse:
    """Convert a maintenance run into a secretless operational status response."""

    return MaintenanceRunStatusResponse(
        id=maintenance_run.id,
        task_name=maintenance_run.task_name,
        status=maintenance_run.status.value,
        started_at=maintenance_run.started_at,
        completed_at=maintenance_run.completed_at,
        summary=maintenance_run.summary_json,
        error_code=maintenance_run.error_code,
    )


def to_workspace_operational_status_response(
    workspace: Workspace,
    status: WorkspaceOperationalStatus,
) -> WorkspaceOperationalStatusResponse:
    """Convert workspace operational status into its public response model."""

    return WorkspaceOperationalStatusResponse(
        workspace_id=workspace.id,
        maintenance_runs=[
            to_maintenance_run_status_response(maintenance_run)
            for maintenance_run in status.maintenance_runs
        ],
    )


@router.get(
    "/{workspace_id}/operations/status",
    response_model=WorkspaceOperationalStatusResponse,
)
def get_workspace_operational_status_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceOperationalStatusResponse:
    """Return secretless operational status for a workspace administrator."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    status = get_workspace_operational_status(session, workspace)
    return to_workspace_operational_status_response(workspace, status)
