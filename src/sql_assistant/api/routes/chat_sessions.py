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
from sql_assistant.platform.models import ChatSession, User
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.schemas import ChatSessionCreateRequest, ChatSessionResponse
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    create_chat_session,
    delete_chat_session,
    get_chat_session,
    list_chat_sessions,
)

router = APIRouter(prefix="/workspaces", tags=["chat sessions"])


def to_chat_session_response(chat_session: ChatSession) -> ChatSessionResponse:
    """Convert a chat session ORM model into a public response model."""

    return ChatSessionResponse(
        id=chat_session.id,
        workspace_id=chat_session.workspace_id,
        title=chat_session.title,
        created_at=chat_session.created_at,
        updated_at=chat_session.updated_at,
    )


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

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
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

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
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
    """Return one chat session owned by the current user inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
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


@router.delete("/{workspace_id}/sessions/{chat_session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_chat_session_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete one chat session owned by the current user inside a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        chat_session = get_chat_session(session, current_user, workspace, chat_session_id)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    if chat_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session was not found.",
        )

    create_audit_log(
        session,
        event_type="chat_session.deleted",
        user=current_user,
        workspace=workspace,
        metadata={"chat_session_id": str(chat_session.id)},
    )
    delete_chat_session(session, chat_session)
    session.commit()
