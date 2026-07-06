from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ChatSession,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)


class WorkspaceAccessError(PermissionError):
    """Raised when a user cannot access a workspace-scoped resource."""


class WorkspaceRoleError(PermissionError):
    """Raised when a user lacks the required workspace role."""


WORKSPACE_ROLE_RANKS: dict[WorkspaceRole, int] = {
    WorkspaceRole.MEMBER: 1,
    WorkspaceRole.ADMIN: 2,
    WorkspaceRole.OWNER: 3,
}


def normalize_chat_session_title(title: str | None) -> str:
    """Normalize a chat session title with a default fallback."""

    normalized_title = " ".join((title or "").strip().split())
    return normalized_title or "New chat"


def get_workspace_membership(
    session: Session,
    user: User,
    workspace: Workspace,
) -> WorkspaceMember | None:
    """Return a user's workspace membership when it exists."""

    statement = select(WorkspaceMember).where(
        WorkspaceMember.user_id == user.id,
        WorkspaceMember.workspace_id == workspace.id,
    )
    return session.scalars(statement).one_or_none()


def user_has_workspace_access(session: Session, user: User, workspace: Workspace) -> bool:
    """Return whether a user belongs to the given workspace."""

    return get_workspace_membership(session, user, workspace) is not None


def user_has_workspace_role(
    session: Session,
    user: User,
    workspace: Workspace,
    required_role: WorkspaceRole,
) -> bool:
    """Return whether a user has at least the required workspace role."""

    membership = get_workspace_membership(session, user, workspace)
    if membership is None:
        return False
    return WORKSPACE_ROLE_RANKS[membership.role] >= WORKSPACE_ROLE_RANKS[required_role]


def require_workspace_access(session: Session, user: User, workspace: Workspace) -> WorkspaceMember:
    """Return membership or raise when a user cannot access a workspace."""

    membership = get_workspace_membership(session, user, workspace)
    if membership is None:
        raise WorkspaceAccessError("User does not have access to this workspace.")
    return membership


def require_workspace_role(
    session: Session,
    user: User,
    workspace: Workspace,
    required_role: WorkspaceRole,
) -> WorkspaceMember:
    """Return membership or raise when a user lacks the required role."""

    membership = require_workspace_access(session, user, workspace)
    if WORKSPACE_ROLE_RANKS[membership.role] < WORKSPACE_ROLE_RANKS[required_role]:
        raise WorkspaceRoleError("User does not have the required workspace role.")
    return membership


def create_chat_session(
    session: Session,
    user: User,
    workspace: Workspace,
    title: str | None = None,
) -> ChatSession:
    """Create a chat session scoped to a user and workspace."""

    require_workspace_access(session, user, workspace)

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

    require_workspace_access(session, user, workspace)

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

    require_workspace_access(session, user, workspace)

    statement = select(ChatSession).where(
        ChatSession.id == chat_session_id,
        ChatSession.user_id == user.id,
        ChatSession.workspace_id == workspace.id,
    )
    return session.scalars(statement).one_or_none()


def delete_chat_session(session: Session, chat_session: ChatSession) -> None:
    """Delete a user-owned chat session."""

    session.delete(chat_session)
    session.flush()


def touch_chat_session(session: Session, chat_session: ChatSession) -> ChatSession:
    """Mark a chat session as recently active."""

    chat_session.updated_at = datetime.now(UTC)
    session.add(chat_session)
    session.flush()
    return chat_session
