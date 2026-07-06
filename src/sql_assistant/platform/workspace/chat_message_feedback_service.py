from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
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
from sql_assistant.platform.workspace.session_service import (
    require_workspace_access,
    touch_chat_session,
)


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


def list_chat_message_feedback_by_message_id(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
    chat_messages: list[ChatMessage],
) -> dict[UUID, ChatMessageFeedback]:
    """Return the current user's feedback keyed by assistant message ID."""

    require_workspace_access(session, user, workspace)
    if chat_session.workspace_id != workspace.id or chat_session.user_id != user.id:
        raise ValueError("Chat session does not belong to the given user and workspace.")

    message_ids = [
        message.id
        for message in chat_messages
        if message.role == ChatMessageRole.ASSISTANT
        and message.workspace_id == workspace.id
        and message.chat_session_id == chat_session.id
        and message.user_id == user.id
    ]
    if not message_ids:
        return {}

    statement = select(ChatMessageFeedback).where(
        ChatMessageFeedback.workspace_id == workspace.id,
        ChatMessageFeedback.chat_session_id == chat_session.id,
        ChatMessageFeedback.user_id == user.id,
        ChatMessageFeedback.chat_message_id.in_(message_ids),
    )
    return {
        feedback.chat_message_id: feedback
        for feedback in session.scalars(statement).all()
    }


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
        try:
            with session.begin_nested():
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
                session.flush()
        except IntegrityError:
            # A concurrent submission inserted feedback for the same
            # (chat_message, user) pair first; fall back to updating it so the
            # write is idempotent instead of surfacing the unique-constraint 500.
            feedback = get_chat_message_feedback(
                session,
                user,
                workspace,
                chat_session,
                chat_message,
            )
            if feedback is None:
                raise
            feedback.rating = rating
            feedback.reason = reason
            feedback.metadata_json = metadata or {}
    else:
        feedback.rating = rating
        feedback.reason = reason
        feedback.metadata_json = metadata or {}
    session.flush()
    touch_chat_session(session, chat_session)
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
