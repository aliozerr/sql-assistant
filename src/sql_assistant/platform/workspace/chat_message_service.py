from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ChatMessage,
    ChatMessageRole,
    ChatSession,
    User,
    Workspace,
)
from sql_assistant.platform.workspace.session_service import (
    require_workspace_access,
    touch_chat_session,
)


def normalize_chat_message_content(content: str) -> str:
    """Normalize chat message content before storage."""

    return content.strip()


def create_chat_message(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
    content: str,
    role: ChatMessageRole = ChatMessageRole.USER,
    metadata: dict[str, object] | None = None,
) -> ChatMessage:
    """Create a chat message scoped to a user-owned workspace chat session."""

    require_workspace_access(session, user, workspace)
    if chat_session.workspace_id != workspace.id or chat_session.user_id != user.id:
        raise ValueError("Chat session does not belong to the given user and workspace.")

    message = ChatMessage(
        workspace=workspace,
        chat_session=chat_session,
        user=user,
        role=role,
        content=normalize_chat_message_content(content),
        metadata_json=metadata or {},
    )
    session.add(message)
    session.flush()
    touch_chat_session(session, chat_session)
    return message


def list_chat_messages(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
) -> list[ChatMessage]:
    """Return messages for a user-owned workspace chat session in creation order."""

    require_workspace_access(session, user, workspace)
    if chat_session.workspace_id != workspace.id or chat_session.user_id != user.id:
        raise ValueError("Chat session does not belong to the given user and workspace.")

    statement = (
        select(ChatMessage)
        .where(
            ChatMessage.workspace_id == workspace.id,
            ChatMessage.chat_session_id == chat_session.id,
            ChatMessage.user_id == user.id,
        )
        .order_by(ChatMessage.created_at, ChatMessage.id)
    )
    return list(session.scalars(statement).all())


def delete_chat_messages(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
) -> int:
    """Delete all messages inside a user-owned workspace chat session."""

    messages = list_chat_messages(session, user, workspace, chat_session)
    for message in messages:
        session.delete(message)
    session.flush()
    touch_chat_session(session, chat_session)
    return len(messages)
