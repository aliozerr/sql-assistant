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
from sql_assistant.platform.models import AuditLog, User, WorkspaceRole
from sql_assistant.platform.observability.audit_service import (
    list_account_audit_logs_for_user,
    list_audit_logs_for_workspace,
)
from sql_assistant.platform.schemas import AuditLogResponse
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["audit logs"])


def to_audit_log_response(audit_log: AuditLog) -> AuditLogResponse:
    """Convert an audit log ORM model into a public response model."""

    return AuditLogResponse(
        id=audit_log.id,
        user_id=audit_log.user_id,
        workspace_id=audit_log.workspace_id,
        event_type=audit_log.event_type,
        metadata=audit_log.metadata_json,
        created_at=audit_log.created_at,
    )


@router.get("/{workspace_id}/audit-logs", response_model=list[AuditLogResponse])
def list_workspace_audit_logs_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[AuditLogResponse]:
    """List audit logs for a workspace that the current user can administer."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    # Workspace events plus the viewer's own account-level auth events (login,
    # registration, etc.), which carry no workspace_id and would otherwise never
    # surface in the workspace audit view.
    workspace_logs = list_audit_logs_for_workspace(session, workspace)
    account_logs = list_account_audit_logs_for_user(session, current_user)
    audit_logs = sorted(
        [*workspace_logs, *account_logs],
        key=lambda audit_log: (audit_log.created_at, audit_log.id),
        reverse=True,
    )
    return [to_audit_log_response(audit_log) for audit_log in audit_logs]
