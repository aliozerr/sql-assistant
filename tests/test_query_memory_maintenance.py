from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.maintenance.query_memory import (
    run_query_memory_embedding_backfill,
    run_query_memory_review_recalculation,
)
from sql_assistant.platform.memory.query_memory_service import maybe_create_query_memory_candidate
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.models import (
    AuditLog,
    ChatMessageFeedbackRating,
    ChatMessageRole,
    DatabaseConnection,
    DatabaseProviderType,
    MaintenanceRun,
    MaintenanceRunStatus,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    QueryMemoryEmbedding,
    User,
    Workspace,
)
from sql_assistant.platform.observability.abuse_guard_service import AbuseGuardError
from sql_assistant.platform.workspace.chat_message_feedback_service import (
    upsert_chat_message_feedback,
)
from sql_assistant.platform.workspace.chat_message_service import create_chat_message
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.session_service import create_chat_session


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_query_memory_embedding_backfill_command_is_bounded_and_recorded(
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", embedding_provider_type="fake")
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Memory Ops")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.sqlite",
    )
    first_candidate = _create_approved_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        question="Show revenue by country",
        sql_hash="sql-hash-1",
    )
    second_candidate = _create_approved_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        question="Show revenue by category",
        sql_hash="sql-hash-2",
    )
    now = datetime(2026, 6, 8, 12, 0, tzinfo=UTC)

    result = run_query_memory_embedding_backfill(
        session,
        settings=settings,
        workspace=workspace,
        limit=1,
        now=now,
    )

    assert result.backfill.attempted == 1
    assert result.backfill.embedded == 1
    assert result.backfill.failed == 0
    assert result.backfill.skipped == 0
    assert result.workspace_id == workspace.id
    assert result.database_connection_id is None
    assert result.limit == 1
    assert result.ran_at == now
    embeddings = list(
        session.scalars(select(QueryMemoryEmbedding).order_by(QueryMemoryEmbedding.created_at))
    )
    assert len(embeddings) == 1
    assert embeddings[0].query_memory_candidate_id == first_candidate.id
    assert embeddings[0].query_memory_candidate_id != second_candidate.id
    maintenance_run = session.get(MaintenanceRun, result.maintenance_run_id)
    assert maintenance_run is not None
    assert maintenance_run.workspace_id == workspace.id
    assert maintenance_run.task_name == "query_memory_embedding_backfill"
    assert maintenance_run.status == MaintenanceRunStatus.SUCCEEDED
    assert maintenance_run.summary_json == {
        "attempted": 1,
        "embedded": 1,
        "failed": 0,
        "skipped": 0,
    }
    assert maintenance_run.metadata_json == {
        "database_connection_id": None,
        "limit": 1,
    }
    audit_log = session.scalar(
        select(AuditLog).where(AuditLog.event_type == "query_memory_embeddings.backfilled")
    )
    assert audit_log is not None
    assert audit_log.user_id is None
    assert audit_log.workspace_id == workspace.id
    assert audit_log.metadata_json == {
        "attempted": 1,
        "database_connection_id": None,
        "embedded": 1,
        "failed": 0,
        "limit": 1,
        "maintenance_run_id": str(result.maintenance_run_id),
        "skipped": 0,
    }


def test_query_memory_embedding_backfill_records_failed_run_after_work_error(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", embedding_provider_type="fake")
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Memory Ops")
    now = datetime(2026, 6, 8, 12, 5, tzinfo=UTC)

    def fail_backfill(*args: object, **kwargs: object) -> object:
        raise RuntimeError("embedding provider unavailable")

    monkeypatch.setattr(
        "sql_assistant.maintenance.query_memory.backfill_query_memory_embeddings",
        fail_backfill,
    )

    with pytest.raises(RuntimeError, match="embedding provider unavailable"):
        run_query_memory_embedding_backfill(
            session,
            settings=settings,
            workspace=workspace,
            limit=1,
            now=now,
        )

    maintenance_runs = list(session.scalars(select(MaintenanceRun)))
    assert len(maintenance_runs) == 1
    maintenance_run = maintenance_runs[0]
    assert maintenance_run.workspace_id == workspace.id
    assert maintenance_run.task_name == "query_memory_embedding_backfill"
    assert maintenance_run.status == MaintenanceRunStatus.FAILED
    assert maintenance_run.completed_at == now.replace(tzinfo=None)
    assert maintenance_run.summary_json == {"limit": 1}
    assert maintenance_run.error_code == "query_memory_embedding_backfill_failed"
    assert maintenance_run.error_message == "embedding provider unavailable"


def test_query_memory_embedding_backfill_rejects_invalid_limit_before_run(
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", embedding_provider_type="fake")
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Memory Ops")

    with pytest.raises(AbuseGuardError, match="limit must be positive"):
        run_query_memory_embedding_backfill(
            session,
            settings=settings,
            workspace=workspace,
            limit=0,
        )

    assert list(session.scalars(select(MaintenanceRun))) == []


def test_query_memory_review_recalculation_updates_bounded_metadata(
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", embedding_provider_type="fake")
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Memory Ops")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.sqlite",
    )
    first_candidate = _create_approved_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        question="Show revenue by country",
        sql_hash="sql-hash-1",
    )
    second_candidate = _create_approved_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        question="Show revenue by category",
        sql_hash="sql-hash-2",
    )
    assert first_candidate.assistant_message is not None
    upsert_chat_message_feedback(
        session,
        user=user,
        workspace=workspace,
        chat_session=first_candidate.assistant_message.chat_session,
        chat_message=first_candidate.assistant_message,
        rating=ChatMessageFeedbackRating.NEGATIVE,
        reason="wrong_data",
    )
    first_candidate.review_metadata_json = {
        "recommendation": {"recommendation": "approve_candidate"},
    }
    second_candidate.review_metadata_json = {
        "recommendation": {"recommendation": "approve_candidate"},
    }
    second_candidate.status = QueryMemoryCandidateStatus.CANDIDATE
    now = datetime(2026, 6, 8, 12, 30, tzinfo=UTC)

    result = run_query_memory_review_recalculation(
        session,
        workspace=workspace,
        candidate_status=QueryMemoryCandidateStatus.APPROVED,
        limit=1,
        now=now,
    )

    assert result.inspected == 1
    assert result.updated == 1
    assert result.workspace_id == workspace.id
    assert result.database_connection_id is None
    assert result.candidate_status == QueryMemoryCandidateStatus.APPROVED
    assert result.limit == 1
    assert result.ran_at == now
    session.refresh(first_candidate)
    session.refresh(second_candidate)
    first_health = first_candidate.review_metadata_json["health"]
    first_recommendation = first_candidate.review_metadata_json["recommendation"]
    assert isinstance(first_health, dict)
    assert isinstance(first_recommendation, dict)
    assert first_health["status"] == "negative_feedback"
    assert first_recommendation["recommendation"] == "needs_review"
    assert second_candidate.review_metadata_json == {
        "recommendation": {"recommendation": "approve_candidate"},
    }
    maintenance_run = session.get(MaintenanceRun, result.maintenance_run_id)
    assert maintenance_run is not None
    assert maintenance_run.workspace_id == workspace.id
    assert maintenance_run.task_name == "query_memory_review_recalculation"
    assert maintenance_run.status == MaintenanceRunStatus.SUCCEEDED
    assert maintenance_run.summary_json == {"inspected": 1, "updated": 1}
    assert maintenance_run.metadata_json == {
        "candidate_status": "approved",
        "database_connection_id": None,
        "limit": 1,
    }
    audit_log = session.scalar(
        select(AuditLog).where(AuditLog.event_type == "query_memory_review.recalculated")
    )
    assert audit_log is not None
    assert audit_log.metadata_json == {
        "candidate_status": "approved",
        "database_connection_id": None,
        "inspected": 1,
        "limit": 1,
        "maintenance_run_id": str(result.maintenance_run_id),
        "updated": 1,
    }


def test_query_memory_review_recalculation_rejects_invalid_limit_before_run(
    session: Session,
) -> None:
    user = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Memory Ops")

    with pytest.raises(AbuseGuardError, match="limit must be positive"):
        run_query_memory_review_recalculation(
            session,
            workspace=workspace,
            limit=0,
        )

    assert list(session.scalars(select(MaintenanceRun))) == []


def _create_approved_candidate(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    question: str,
    sql_hash: str,
) -> QueryMemoryCandidate:
    chat_session = create_chat_session(session, user, workspace, "Memory backfill")
    user_message = create_chat_message(session, user, workspace, chat_session, question)
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "The result is ready.",
        role=ChatMessageRole.ASSISTANT,
    )
    candidate = maybe_create_query_memory_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        user_message=user_message,
        assistant_message=assistant_message,
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "schema_hash": "schema-hash-123",
            "sql_generation": {
                "sql": f"SELECT '{question}' AS question",
                "sql_hash": sql_hash,
                "confidence": 0.9,
                "explanation": "Backfill test query.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {
                "columns": ["question"],
                "row_count": 1,
                "row_limit": 100,
            },
        },
    )
    assert candidate is not None
    candidate.status = QueryMemoryCandidateStatus.APPROVED
    session.flush()
    return candidate
