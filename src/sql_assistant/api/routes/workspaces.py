from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_user_workspace_role,
    get_workspace_or_404,
    to_workspace_response,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.models import User, WorkspaceRole
from sql_assistant.platform.schemas import WorkspaceCreateRequest, WorkspaceResponse
from sql_assistant.platform.service import (
    DuplicateWorkspaceSlugError,
    create_workspace,
    delete_workspace,
    list_user_workspaces,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace_endpoint(
    payload: WorkspaceCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceResponse:
    """Create a workspace owned by the current user."""

    try:
        workspace = create_workspace(
            session,
            owner=current_user,
            name=payload.name,
            slug=payload.slug,
        )
    except DuplicateWorkspaceSlugError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A workspace with this slug already exists.",
        ) from error

    create_audit_log(
        session,
        event_type="workspace.created",
        user=current_user,
        workspace=workspace,
        metadata={"slug": workspace.slug},
    )
    session.commit()
    session.refresh(workspace)
    return to_workspace_response(workspace, current_user)


@router.get("", response_model=list[WorkspaceResponse])
def list_workspaces_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[WorkspaceResponse]:
    """List workspaces where the current user has membership."""

    workspaces = list_user_workspaces(session, current_user)
    return [to_workspace_response(workspace, current_user) for workspace in workspaces]


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete a workspace when the current user is its owner."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        workspace_role = get_user_workspace_role(workspace, current_user)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this workspace.",
        ) from error

    if workspace_role != WorkspaceRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace owners can delete workspaces.",
        )

    create_audit_log(
        session,
        event_type="workspace.deleted",
        user=current_user,
        metadata={"workspace_id": str(workspace.id), "slug": workspace.slug},
    )
    delete_workspace(session, workspace)
    session.commit()
