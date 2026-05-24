from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import User, Workspace, WorkspaceRole
from sql_assistant.platform.schemas import WorkspaceCreateRequest, WorkspaceResponse
from sql_assistant.platform.service import (
    DuplicateWorkspaceSlugError,
    create_workspace,
    list_user_workspaces,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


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
    )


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
