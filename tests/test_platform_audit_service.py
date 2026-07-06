from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.maintenance.audit_logs import prune_audit_logs
from sql_assistant.platform.models import MaintenanceRun, MaintenanceRunStatus
from sql_assistant.platform.observability.audit_service import (
    create_audit_log,
    list_audit_logs_for_user,
    list_audit_logs_for_workspace,
    prune_old_audit_logs,
)
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_create_audit_log_stores_event_metadata(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    audit_log = create_audit_log(
        session,
        event_type="workspace.created",
        user=user,
        workspace=workspace,
        metadata={"slug": workspace.slug},
    )

    assert audit_log.user == user
    assert audit_log.workspace == workspace
    assert audit_log.event_type == "workspace.created"
    assert audit_log.metadata_json == {"slug": "ada-analytics"}


def test_create_audit_log_defaults_to_empty_metadata(session: Session) -> None:
    audit_log = create_audit_log(session, event_type="system.started")

    assert audit_log.metadata_json == {}
    assert audit_log.user is None
    assert audit_log.workspace is None


def test_create_audit_log_redacts_secret_metadata(session: Session) -> None:
    audit_log = create_audit_log(
        session,
        event_type="llm_provider.created",
        metadata={
            "api_key": "sk-secret",
            "total_tokens": 42,
            "nested": {"password": "database-secret"},
            "long_text": "x" * 1200,
        },
    )

    assert audit_log.metadata_json["api_key"] == "[redacted]"
    assert audit_log.metadata_json["total_tokens"] == 42
    assert audit_log.metadata_json["nested"] == {"password": "[redacted]"}
    assert audit_log.metadata_json["long_text"] == f"{'x' * 997}..."


def test_list_audit_logs_for_user_returns_user_events(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    first_log = create_audit_log(session, event_type="auth.login", user=user)
    second_log = create_audit_log(session, event_type="auth.logout", user=user)
    create_audit_log(session, event_type="auth.login", user=other_user)

    logs = list_audit_logs_for_user(session, user)

    assert logs == [second_log, first_log]


def test_list_audit_logs_for_workspace_returns_workspace_events(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=user, name="Grace Analytics")
    first_log = create_audit_log(session, event_type="workspace.created", workspace=workspace)
    second_log = create_audit_log(session, event_type="chat_session.created", workspace=workspace)
    create_audit_log(session, event_type="workspace.created", workspace=other_workspace)

    logs = list_audit_logs_for_workspace(session, workspace)

    assert logs == [second_log, first_log]


def test_prune_old_audit_logs_removes_expired_events(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    now = datetime(2026, 5, 30, tzinfo=UTC)
    old_log = create_audit_log(session, event_type="old.event", user=user, workspace=workspace)
    old_log.created_at = now - timedelta(days=181)
    recent_log = create_audit_log(
        session,
        event_type="recent.event",
        user=user,
        workspace=workspace,
    )
    recent_log.created_at = now - timedelta(days=10)
    session.flush()

    deleted_count = prune_old_audit_logs(session, retention_days=180, now=now)

    assert deleted_count == 1
    assert list_audit_logs_for_workspace(session, workspace) == [recent_log]


def test_prune_audit_logs_maintenance_command_commits_deleted_events(session: Session) -> None:
    user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Grace Analytics")
    now = datetime(2026, 5, 30, tzinfo=UTC)
    old_log = create_audit_log(session, event_type="old.event", user=user, workspace=workspace)
    old_log.created_at = now - timedelta(days=31)
    recent_log = create_audit_log(
        session,
        event_type="recent.event",
        user=user,
        workspace=workspace,
    )
    recent_log.created_at = now - timedelta(days=2)
    session.flush()

    result = prune_audit_logs(session, retention_days=30, now=now)

    assert result.deleted_count == 1
    assert result.retention_days == 30
    assert result.pruned_at == now
    assert result.maintenance_run_id is not None
    assert list_audit_logs_for_workspace(session, workspace) == [recent_log]
    maintenance_run = session.get(MaintenanceRun, result.maintenance_run_id)
    assert maintenance_run is not None
    assert maintenance_run.task_name == "audit_log_prune"
    assert maintenance_run.status == MaintenanceRunStatus.SUCCEEDED
    assert maintenance_run.summary_json == {"deleted_count": 1}
    assert maintenance_run.metadata_json == {"retention_days": 30}
