from __future__ import annotations

from typing import NoReturn
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.platform.models import User, Workspace, WorkspaceRole
from sql_assistant.platform.schemas import WorkspaceResponse
from sql_assistant.platform.workspace.service import get_workspace_by_id
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
)


def get_user_workspace_role(workspace: Workspace, user: User) -> WorkspaceRole:
    """Return the user's role in a workspace."""

    for member in workspace.members:
        if member.user_id == user.id:
            return member.role
    raise ValueError("User is not a member of this workspace.")


def to_workspace_response(workspace: Workspace, user: User) -> WorkspaceResponse:
    """Convert a workspace ORM model into a user-scoped response model."""

    return WorkspaceResponse(
        id=workspace.id,
        name=workspace.name,
        slug=workspace.slug,
        role=get_user_workspace_role(workspace, user),
        response_language=workspace.response_language,
        improvement_telemetry_enabled=workspace.improvement_telemetry_enabled,
        llm_schema_sample_sharing_enabled=(
            workspace.llm_schema_sample_sharing_enabled
        ),
        llm_result_sharing_enabled=workspace.llm_result_sharing_enabled,
        query_memory_embedding_sharing_enabled=(
            workspace.query_memory_embedding_sharing_enabled
        ),
    )


def get_workspace_or_404(session: Session, workspace_id: UUID) -> Workspace:
    """Return a workspace by id or raise a 404 HTTP error."""

    workspace = get_workspace_by_id(session, workspace_id)
    if workspace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace was not found.",
        )
    return workspace


def get_workspace_for_member_or_404(
    session: Session,
    workspace_id: UUID,
    user: User,
) -> Workspace:
    """Return a workspace only when the user is already a member."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        get_user_workspace_role(workspace, user)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace was not found.",
        ) from error
    return workspace


def raise_workspace_forbidden_error(error: WorkspaceAccessError | WorkspaceRoleError) -> NoReturn:
    """Convert a workspace authorization error into an HTTP 403 response."""

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have access to this workspace.",
    ) from error
