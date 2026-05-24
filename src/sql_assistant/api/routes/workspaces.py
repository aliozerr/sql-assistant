from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.models import ChatSession, User, Workspace, WorkspaceRole
from sql_assistant.platform.schemas import (
    ChatSessionCreateRequest,
    ChatSessionResponse,
    WorkspaceCreateRequest,
    WorkspaceResponse,
)
from sql_assistant.platform.service import (
    DuplicateWorkspaceSlugError,
    create_workspace,
    get_workspace_by_id,
    list_user_workspaces,
)
from sql_assistant.platform.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    create_chat_session,
    get_chat_session,
    list_chat_sessions,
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


def to_chat_session_response(chat_session: ChatSession) -> ChatSessionResponse:
    """Convert a chat session ORM model into a public response model."""

    return ChatSessionResponse(
        id=chat_session.id,
        workspace_id=chat_session.workspace_id,
        title=chat_session.title,
        created_at=chat_session.created_at,
        updated_at=chat_session.updated_at,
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


def raise_workspace_forbidden_error(error: WorkspaceAccessError | WorkspaceRoleError) -> None:
    """Convert a workspace authorization error into an HTTP 403 response."""

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have access to this workspace.",
    ) from error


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


@router.post(
    "/{workspace_id}/sessions",
    response_model=ChatSessionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_chat_session_endpoint(
    workspace_id: UUID,
    payload: ChatSessionCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ChatSessionResponse:
    """Create a chat session inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        chat_session = create_chat_session(
            session,
            user=current_user,
            workspace=workspace,
            title=payload.title,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    create_audit_log(
        session,
        event_type="chat_session.created",
        user=current_user,
        workspace=workspace,
        metadata={"chat_session_id": str(chat_session.id)},
    )
    session.commit()
    session.refresh(chat_session)
    return to_chat_session_response(chat_session)


@router.get("/{workspace_id}/sessions", response_model=list[ChatSessionResponse])
def list_chat_sessions_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[ChatSessionResponse]:
    """List chat sessions owned by the current user inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        chat_sessions = list_chat_sessions(session, current_user, workspace)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    return [to_chat_session_response(chat_session) for chat_session in chat_sessions]


@router.get("/{workspace_id}/sessions/{chat_session_id}", response_model=ChatSessionResponse)
def get_chat_session_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ChatSessionResponse:
    """Return a single user-owned chat session inside a workspace."""

    workspace = get_workspace_or_404(session, workspace_id)
    try:
        chat_session = get_chat_session(session, current_user, workspace, chat_session_id)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    if chat_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session was not found.",
        )
    return to_chat_session_response(chat_session)
