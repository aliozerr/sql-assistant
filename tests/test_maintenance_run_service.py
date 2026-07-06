from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.models import MaintenanceRun, MaintenanceRunStatus
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_committed_maintenance_run,
    create_maintenance_run,
    fail_committed_maintenance_run_after_rollback,
    list_maintenance_runs_for_workspace,
)
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_create_maintenance_run_stores_secretless_running_status(session: Session) -> None:
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ops Workspace")
    started_at = datetime(2026, 6, 8, 10, 0, tzinfo=UTC)

    maintenance_run = create_maintenance_run(
        session,
        task_name="audit_log_prune",
        workspace=workspace,
        user=user,
        metadata={"retention_days": 90},
        now=started_at,
    )

    assert maintenance_run.workspace == workspace
    assert maintenance_run.user == user
    assert maintenance_run.task_name == "audit_log_prune"
    assert maintenance_run.status == MaintenanceRunStatus.RUNNING
    assert maintenance_run.started_at == started_at
    assert maintenance_run.completed_at is None
    assert maintenance_run.summary_json == {}
    assert maintenance_run.metadata_json == {"retention_days": 90}


def test_complete_maintenance_run_stores_summary_and_truncates_error(
    session: Session,
) -> None:
    started_at = datetime(2026, 6, 8, 10, 0, tzinfo=UTC)
    completed_at = started_at + timedelta(seconds=30)
    maintenance_run = create_maintenance_run(
        session,
        task_name="workspace_invitation_cleanup",
        now=started_at,
    )

    complete_maintenance_run(
        session,
        maintenance_run,
        status=MaintenanceRunStatus.FAILED,
        summary={"revoked_count": 0},
        error_code="provider_unavailable",
        error_message="x" * 300,
        now=completed_at,
    )

    assert maintenance_run.status == MaintenanceRunStatus.FAILED
    assert maintenance_run.completed_at == completed_at
    assert maintenance_run.summary_json == {"revoked_count": 0}
    assert maintenance_run.error_code == "provider_unavailable"
    assert maintenance_run.error_message == "x" * 240


def test_complete_maintenance_run_rejects_running_final_status(session: Session) -> None:
    maintenance_run = create_maintenance_run(
        session,
        task_name="workspace_invitation_cleanup",
    )

    with pytest.raises(ValueError, match="cannot remain running"):
        complete_maintenance_run(
            session,
            maintenance_run,
            status=MaintenanceRunStatus.RUNNING,
        )


def test_fail_committed_maintenance_run_after_rollback_persists_failed_status(
    session: Session,
) -> None:
    started_at = datetime(2026, 6, 8, 10, 0, tzinfo=UTC)
    completed_at = started_at + timedelta(minutes=1)
    maintenance_run = create_committed_maintenance_run(
        session,
        task_name="query_memory_embedding_backfill",
        metadata={"limit": 25},
        now=started_at,
    )
    maintenance_run_id = maintenance_run.id

    create_maintenance_run(session, task_name="uncommitted-child")

    failed_run = fail_committed_maintenance_run_after_rollback(
        session,
        maintenance_run_id,
        summary={"limit": 25},
        error_code="provider_unavailable",
        error_message="provider exploded",
        now=completed_at,
    )

    assert failed_run is not None
    assert failed_run.status == MaintenanceRunStatus.FAILED
    assert failed_run.completed_at == completed_at.replace(tzinfo=None)
    assert failed_run.summary_json == {"limit": 25}
    assert failed_run.error_code == "provider_unavailable"
    assert failed_run.error_message == "provider exploded"
    assert session.get(MaintenanceRun, maintenance_run_id) is not None
    assert len(session.scalars(select(MaintenanceRun)).all()) == 1


def test_list_maintenance_runs_for_workspace_returns_newest_first(
    session: Session,
) -> None:
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ops Workspace")
    other_workspace = create_workspace(session, owner=user, name="Other Workspace")
    first_run = create_maintenance_run(
        session,
        task_name="first",
        workspace=workspace,
        now=datetime(2026, 6, 8, 10, 0, tzinfo=UTC),
    )
    second_run = create_maintenance_run(
        session,
        task_name="second",
        workspace=workspace,
        now=datetime(2026, 6, 8, 11, 0, tzinfo=UTC),
    )
    create_maintenance_run(
        session,
        task_name="other",
        workspace=other_workspace,
        now=datetime(2026, 6, 8, 12, 0, tzinfo=UTC),
    )
    session.flush()

    runs = list_maintenance_runs_for_workspace(session, workspace)

    assert runs == [second_run, first_run]
