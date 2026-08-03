from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.maintenance.data_retention import prune_chat_history
from sql_assistant.platform.models import ChatMessage, ChatSession, MaintenanceRun
from sql_assistant.platform.workspace.chat_message_service import create_chat_message
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.session_service import create_chat_session


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    with factory() as db_session:
        yield db_session


def test_prune_chat_history_deletes_only_sessions_older_than_retention(
    session: Session,
) -> None:
    """The command deletes expired rows while preserving active chat history."""

    now = datetime(2026, 8, 3, 12, tzinfo=UTC)
    user = create_user(session, email="retention@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Retention")
    expired = create_chat_session(session, user, workspace, "Expired")
    active = create_chat_session(session, user, workspace, "Active")
    create_chat_message(
        session,
        user,
        workspace,
        expired,
        "Persisted sensitive result",
        metadata={"sql_execution": {"rows": [{"secret": "delete-me"}]}},
    )
    create_chat_message(session, user, workspace, active, "Keep me")
    expired.updated_at = now - timedelta(days=31)
    active.updated_at = now - timedelta(days=30)
    session.commit()
    expired_id = expired.id
    active_id = active.id

    result = prune_chat_history(session, retention_days=30, now=now)

    assert result.deleted_session_count == 1
    assert session.get(ChatSession, expired_id) is None
    assert session.get(ChatSession, active_id) is not None
    assert session.query(ChatMessage).count() == 1
    maintenance_run = session.get(MaintenanceRun, result.maintenance_run_id)
    assert maintenance_run is not None
    assert maintenance_run.status.value == "succeeded"
    assert maintenance_run.summary_json == {"deleted_session_count": 1}


def test_prune_chat_history_rejects_non_positive_retention(session: Session) -> None:
    """Invalid retention cannot silently disable deletion."""

    with pytest.raises(ValueError, match="at least one day"):
        prune_chat_history(session, retention_days=0)

    maintenance_run = session.query(MaintenanceRun).one()
    assert maintenance_run.status.value == "failed"
    assert maintenance_run.error_code == "chat_history_prune_failed"
