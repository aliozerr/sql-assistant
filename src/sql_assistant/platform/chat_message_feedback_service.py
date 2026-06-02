from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ChatMessage,
    ChatMessageFeedback,
    ChatMessageFeedbackRating,
    ChatMessageRole,
    ChatSession,
    User,
    Workspace,
)
from sql_assistant.platform.session_service import require_workspace_access


def get_chat_message_for_feedback(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
    message_id: UUID,
) -> ChatMessage | None:
    """Return a user-owned assistant message that can receive feedback."""

    require_workspace_access(session, user, workspace)
    if chat_session.workspace_id != workspace.id or chat_session.user_id != user.id:
        raise ValueError("Chat session does not belong to the given user and workspace.")

    statement = select(ChatMessage).where(
        ChatMessage.id == message_id,
        ChatMessage.workspace_id == workspace.id,
        ChatMessage.chat_session_id == chat_session.id,
        ChatMessage.user_id == user.id,
        ChatMessage.role == ChatMessageRole.ASSISTANT,
    )
    return session.scalar(statement)


def get_chat_message_feedback(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
    chat_message: ChatMessage,
) -> ChatMessageFeedback | None:
    """Return the current user's feedback for an assistant message."""

    _validate_feedback_scope(user, workspace, chat_session, chat_message)
    statement = select(ChatMessageFeedback).where(
        ChatMessageFeedback.workspace_id == workspace.id,
        ChatMessageFeedback.chat_session_id == chat_session.id,
        ChatMessageFeedback.chat_message_id == chat_message.id,
        ChatMessageFeedback.user_id == user.id,
    )
    return session.scalar(statement)


def upsert_chat_message_feedback(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
    chat_message: ChatMessage,
    *,
    rating: ChatMessageFeedbackRating,
    reason: str | None = None,
    metadata: dict[str, object] | None = None,
) -> ChatMessageFeedback:
    """Create or update the current user's feedback for an assistant message."""

    _validate_feedback_scope(user, workspace, chat_session, chat_message)
    feedback = get_chat_message_feedback(
        session,
        user,
        workspace,
        chat_session,
        chat_message,
    )
    if feedback is None:
        feedback = ChatMessageFeedback(
            workspace=workspace,
            chat_session=chat_session,
            chat_message=chat_message,
            user=user,
            rating=rating,
            reason=reason,
            metadata_json=metadata or {},
        )
        session.add(feedback)
    else:
        feedback.rating = rating
        feedback.reason = reason
        feedback.metadata_json = metadata or {}
    session.flush()
    return feedback


def _validate_feedback_scope(
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
    chat_message: ChatMessage,
) -> None:
    if chat_session.workspace_id != workspace.id or chat_session.user_id != user.id:
        raise ValueError("Chat session does not belong to the given user and workspace.")
    if (
        chat_message.workspace_id != workspace.id
        or chat_message.chat_session_id != chat_session.id
        or chat_message.user_id != user.id
    ):
        raise ValueError("Chat message does not belong to the given user session.")
    if chat_message.role != ChatMessageRole.ASSISTANT:
        raise ValueError("Feedback can only be recorded for assistant messages.")
