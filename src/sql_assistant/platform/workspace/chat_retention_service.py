from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import ChatSession


def prune_old_chat_sessions(
    session: Session,
    *,
    retention_days: int,
    now: datetime | None = None,
) -> int:
    """Delete inactive chat sessions and their persisted messages after retention."""

    if retention_days <= 0:
        raise ValueError("Chat history retention must be at least one day.")
    resolved_now = now or datetime.now(UTC)
    cutoff = resolved_now - timedelta(days=retention_days)
    statement = select(ChatSession).where(ChatSession.updated_at < cutoff)
    expired_sessions = list(session.scalars(statement).all())
    for chat_session in expired_sessions:
        session.delete(chat_session)
    session.flush()
    return len(expired_sessions)
