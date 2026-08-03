from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.memory.query_memory_embedding_service import (
    ensure_query_memory_embedding,
)
from sql_assistant.platform.memory.query_memory_service import (
    build_query_memory_review_metadata,
    get_query_memory_candidate,
    hash_query_memory_question,
    list_query_memory_candidates,
    maybe_create_query_memory_candidate,
    update_query_memory_candidate_review,
)
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.models import (
    ChatMessageRole,
    DatabaseProviderType,
    DatabaseSchemaSnapshot,
    QueryMemoryCandidateStatus,
    QueryMemoryEmbeddingStatus,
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


def test_maybe_create_query_memory_candidate_stores_safe_successful_query(
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.sqlite",
    )
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Show revenue by country",
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "TR has 120 revenue.",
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
                "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                "sql_hash": "sql-hash-123",
                "confidence": 0.82,
                "explanation": "Aggregates revenue by country.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "quality_judge": {
                "status": "passed",
                "score": 0.9,
            },
            "llm_judge": {
                "status": "passed",
                "score": 0.91,
                "recommended_action": "allow_review",
            },
            "sql_execution": {
                "columns": ["country", "revenue"],
                "rows": [{"country": "TR", "revenue": 120}],
                "row_count": 1,
                "row_limit": 100,
                "duration_ms": 12,
                "timeout_seconds": 10,
                "timeout_enforced": False,
            },
        },
    )

    assert candidate is not None
    assert candidate.status == QueryMemoryCandidateStatus.CANDIDATE
    assert candidate.question == "Show revenue by country"
    assert candidate.question_hash == hash_query_memory_question(
        "Show revenue by country"
    )
    assert candidate.sql_hash == "sql-hash-123"
    assert candidate.schema_hash == "schema-hash-123"
    assert candidate.confidence == 0.82
    assert candidate.review_metadata_json["recommendation"] == {
        "recommendation": "needs_review",
        "score": 1.0,
        "reasons": [
            "pipeline_answered",
            "execution_succeeded",
            "validation_passed",
            "quality_passed",
            "llm_judge_passed",
            "positive_feedback_missing",
        ],
    }
    assert candidate.review_metadata_json["quality_judge"] == {
        "status": "passed",
        "score": 0.9,
    }
    assert candidate.review_metadata_json["llm_judge"] == {
        "status": "passed",
        "score": 0.91,
        "recommended_action": "allow_review",
    }
    assert candidate.execution_metadata_json == {
        "columns": ["country", "revenue"],
        "row_count": 1,
        "row_limit": 100,
        "duration_ms": 12,
        "timeout_seconds": 10,
        "timeout_enforced": False,
    }
    assert "rows" not in candidate.execution_metadata_json
    assert list_query_memory_candidates(session, workspace) == [candidate]
    assert (
        list_query_memory_candidates(
            session,
            workspace,
            candidate_status=QueryMemoryCandidateStatus.APPROVED,
        )
        == []
    )
    assert get_query_memory_candidate(session, workspace, candidate.id) == candidate

    duplicate_candidate = maybe_create_query_memory_candidate(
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
                "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                "sql_hash": "sql-hash-123",
                "confidence": 0.82,
                "explanation": "Aggregates revenue by country.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {"columns": [], "row_count": 0},
        },
    )

    assert duplicate_candidate is None

    reviewed_candidate = update_query_memory_candidate_review(
        candidate,
        reviewer=user,
        status=QueryMemoryCandidateStatus.APPROVED,
        review_note="Looks reusable.",
    )

    assert reviewed_candidate.status == QueryMemoryCandidateStatus.APPROVED
    assert reviewed_candidate.review_metadata_json["reviewed_by_user_id"] == str(user.id)
    assert reviewed_candidate.review_metadata_json["review_note"] == "Looks reusable."
    assert reviewed_candidate.review_metadata_json["recommendation"] == {
        "recommendation": "needs_review",
        "score": 1.0,
        "reasons": [
            "pipeline_answered",
            "execution_succeeded",
            "validation_passed",
            "quality_passed",
            "llm_judge_passed",
            "positive_feedback_missing",
        ],
    }
    assert reviewed_candidate.review_metadata_json["quality_judge"] == {
        "status": "passed",
        "score": 0.9,
    }
    assert reviewed_candidate.review_metadata_json["llm_judge"] == {
        "status": "passed",
        "score": 0.91,
        "recommended_action": "allow_review",
    }
    assert "reviewed_at" in reviewed_candidate.review_metadata_json
    assert (
        list_query_memory_candidates(
            session,
            workspace,
            candidate_status=QueryMemoryCandidateStatus.APPROVED,
        )
        == [candidate]
    )

    embedding = ensure_query_memory_embedding(
        session,
        candidate,
        Settings(embedding_provider_type="fake", embedding_dimensions=4),
    )

    assert embedding is not None
    assert embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED
    assert embedding.embedding_provider_type == "fake"
    assert embedding.embedding_model == "fake-deterministic"
    assert embedding.embedding_dimensions == 4
    assert len(embedding.embedding_json) == 4

    preserved_embedding = ensure_query_memory_embedding(
        session,
        candidate,
        Settings(embedding_provider_type="fake", embedding_dimensions=4),
    )

    assert preserved_embedding is embedding
    assert preserved_embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED
    assert preserved_embedding.embedding_json == embedding.embedding_json
    assert preserved_embedding.error_code is None

    refreshed_embedding = ensure_query_memory_embedding(
        session,
        candidate,
        Settings(embedding_provider_type="fake", embedding_dimensions=6),
    )

    assert refreshed_embedding is embedding
    assert refreshed_embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED
    assert refreshed_embedding.embedding_provider_type == "fake"
    assert refreshed_embedding.embedding_model == "fake-deterministic"
    assert refreshed_embedding.embedding_dimensions == 6
    assert len(refreshed_embedding.embedding_json) == 6


def test_build_query_memory_review_metadata_detects_schema_drift(
    session: Session,
) -> None:
    """Approved memory health flags stale schema without changing review status."""

    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.sqlite",
    )
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Show revenue by country",
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "TR has 120 revenue.",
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
            "schema_hash": "old-schema-hash",
            "sql_generation": {
                "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                "sql_hash": "sql-hash-123",
                "confidence": 0.82,
                "explanation": "Aggregates revenue by country.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {"columns": ["country", "revenue"], "row_count": 1},
        },
    )
    assert candidate is not None
    candidate.status = QueryMemoryCandidateStatus.APPROVED
    session.add(
        DatabaseSchemaSnapshot(
            workspace=workspace,
            database_connection=database_connection,
            schema_hash="new-schema-hash",
            table_count=1,
            schema_json={"tables": []},
        )
    )
    session.flush()

    metadata = build_query_memory_review_metadata(candidate, feedback_summary={})

    assert candidate.status == QueryMemoryCandidateStatus.APPROVED
    assert metadata["health"] == {
        "status": "stale_schema",
        "reasons": ["schema_hash_changed"],
        "candidate_schema_hash": "old-schema-hash",
        "current_schema_hash": "new-schema-hash",
    }


def test_ensure_query_memory_embedding_records_provider_failure(session: Session) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.sqlite",
    )
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Show revenue by country",
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "TR has 120 revenue.",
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
            "sql_generation": {
                "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                "sql_hash": "sql-hash-123",
                "confidence": 0.82,
                "explanation": "Aggregates revenue by country.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {"columns": [], "row_count": 0},
        },
    )
    assert candidate is not None
    update_query_memory_candidate_review(
        candidate,
        reviewer=user,
        status=QueryMemoryCandidateStatus.APPROVED,
    )

    embedding = ensure_query_memory_embedding(
        session,
        candidate,
        Settings(embedding_provider_type=None),
    )

    assert embedding is not None
    assert embedding.status == QueryMemoryEmbeddingStatus.FAILED
    assert embedding.error_code == "EmbeddingProviderError"


def test_ensure_query_memory_embedding_preserves_existing_embedding_on_refresh_failure(
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.query_memory_embedding_sharing_enabled = True
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.sqlite",
    )
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Show revenue by country",
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "TR has 120 revenue.",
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
            "sql_generation": {
                "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                "sql_hash": "sql-hash-123",
                "confidence": 0.82,
                "explanation": "Aggregates revenue by country.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {"columns": [], "row_count": 0},
        },
    )
    assert candidate is not None
    update_query_memory_candidate_review(
        candidate,
        reviewer=user,
        status=QueryMemoryCandidateStatus.APPROVED,
    )

    embedding = ensure_query_memory_embedding(
        session,
        candidate,
        Settings(embedding_provider_type="fake", embedding_dimensions=4),
    )
    assert embedding is not None
    original_text = embedding.embedding_text
    original_json = list(embedding.embedding_json)
    original_model = embedding.embedding_model

    candidate.generation_metadata_json = {"explanation": "Updated explanation."}
    preserved_embedding = ensure_query_memory_embedding(
        session,
        candidate,
        Settings(embedding_provider_type="local_http", embedding_dimensions=4),
    )

    assert preserved_embedding is embedding
    assert preserved_embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED
    assert preserved_embedding.embedding_text == original_text
    assert preserved_embedding.embedding_json == original_json
    assert preserved_embedding.embedding_provider_type == "fake"
    assert preserved_embedding.embedding_model == original_model
    assert preserved_embedding.error_code == "EmbeddingProviderError"


def test_maybe_create_query_memory_candidate_skips_unsuccessful_query(
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.sqlite",
    )
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Delete old orders",
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "That query is not allowed.",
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
            "query_pipeline_status": "validation_failed",
            "sql_generation": {
                "sql": "DELETE FROM orders",
                "sql_hash": "sql-hash-123",
            },
            "sql_validation": {"is_valid": False},
            "sql_execution_status": "not_started",
        },
    )

    assert candidate is None
    assert list_query_memory_candidates(session, workspace) == []
