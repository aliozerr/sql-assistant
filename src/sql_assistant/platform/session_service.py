from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import ChatSession, User, Workspace, WorkspaceMember


class WorkspaceAccessError(PermissionError):
    """Raised when a user cannot access a workspace-scoped resource."""


def normalize_chat_session_title(title: str | None) -> str:
    """Normalize a chat session title with a default fallback."""

    normalized_title = " ".join((title or "").strip().split())
    return normalized_title or "New chat"


def user_has_workspace_access(session: Session, user: User, workspace: Workspace) -> bool:
    """Return whether a user belongs to the given workspace."""

    statement = select(WorkspaceMember).where(
        WorkspaceMember.user_id == user.id,
        WorkspaceMember.workspace_id == workspace.id,
    )
    return session.scalars(statement).first() is not None


def create_chat_session(
    session: Session,
    user: User,
    workspace: Workspace,
    title: str | None = None,
) -> ChatSession:
    """Create a chat session scoped to a user and workspace."""

    if not user_has_workspace_access(session, user, workspace):
        raise WorkspaceAccessError("User does not have access to this workspace.")

    chat_session = ChatSession(
        user=user,
        workspace=workspace,
        title=normalize_chat_session_title(title),
    )
    session.add(chat_session)
    session.flush()
    return chat_session


def list_chat_sessions(session: Session, user: User, workspace: Workspace) -> list[ChatSession]:
    """Return chat sessions owned by a user inside a workspace."""

    if not user_has_workspace_access(session, user, workspace):
        raise WorkspaceAccessError("User does not have access to this workspace.")

    statement = (
        select(ChatSession)
        .where(ChatSession.user_id == user.id, ChatSession.workspace_id == workspace.id)
        .order_by(ChatSession.updated_at.desc())
    )
    return list(session.scalars(statement).all())


def get_chat_session(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session_id: UUID,
) -> ChatSession | None:
    """Return a user-owned chat session inside a workspace when it exists."""

    if not user_has_workspace_access(session, user, workspace):
        raise WorkspaceAccessError("User does not have access to this workspace.")

    statement = select(ChatSession).where(
        ChatSession.id == chat_session_id,
        ChatSession.user_id == user.id,
        ChatSession.workspace_id == workspace.id,
    )
    return session.scalars(statement).one_or_none()
