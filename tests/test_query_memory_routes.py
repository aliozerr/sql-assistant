from __future__ import annotations

from collections.abc import Generator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.memory.query_memory_service import maybe_create_query_memory_candidate
from sql_assistant.platform.models import (
    AuditLog,
    ChatMessageFeedbackRating,
    ChatMessageRole,
    DatabaseConnection,
    DatabaseSchemaSnapshot,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    QueryMemoryEmbedding,
    QueryMemoryEmbeddingStatus,
    User,
    Workspace,
)
from sql_assistant.platform.workspace.chat_message_feedback_service import (
    upsert_chat_message_feedback,
)
from sql_assistant.platform.workspace.chat_message_service import create_chat_message
from sql_assistant.platform.workspace.session_service import create_chat_session


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        email_from_address=None,
        smtp_host=None,
        embedding_provider_type=None,
    )


@pytest.fixture
def client(session: Session, settings: Settings) -> Generator[TestClient]:
    app = create_app()

    def override_db_session() -> Generator[Session]:
        yield session

    def override_settings() -> Settings:
        return settings

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_settings] = override_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def register_and_get_token(client: TestClient, email: str) -> str:
    """Register a user, verify the email, and return its access token."""

    register_response = client.post(
        "/auth/register",
        json={"email": email, "password": "Correct-password1!"},
    )
    assert register_response.status_code == 201, register_response.text
    verification_code = register_response.json()["email_verification_code"]
    verify_response = client.post(
        "/auth/verify-email",
        json={"email": email, "code": verification_code},
    )
    return str(verify_response.json()["access_token"])


def auth_headers(token: str) -> dict[str, str]:
    """Return authorization headers for a bearer token."""

    return {"Authorization": f"Bearer {token}"}


def create_workspace(client: TestClient, token: str, name: str) -> dict[str, str]:
    """Create a workspace through the public API."""

    response = client.post(
        "/workspaces",
        json={"name": name},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def create_database_connection(
    client: TestClient,
    token: str,
    workspace_id: str,
) -> dict[str, str]:
    """Create a SQLite database connection through the public API."""

    response = client.post(
        f"/workspaces/{workspace_id}/database-connections",
        json={
            "name": "Northwind",
            "provider_type": "sqlite",
            "database_name": "/tmp/sql-assistant-query-memory.db",
        },
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def seed_query_memory_candidate(
    session: Session,
    *,
    email: str,
    workspace_id: str,
    database_connection_id: str,
    question: str = "Show revenue by country",
    sql_hash: str = "sql-hash-123",
) -> QueryMemoryCandidate:
    """Create a successful candidate memory for route tests."""

    user = session.scalar(select(User).where(User.email == email))
    workspace = session.get(Workspace, UUID(workspace_id))
    database_connection = session.get(DatabaseConnection, UUID(database_connection_id))
    assert user is not None
    assert workspace is not None
    assert database_connection is not None

    chat_session = create_chat_session(session, user, workspace, "Memory review")
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        question,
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
                "sql_hash": sql_hash,
                "confidence": 0.82,
                "explanation": "Aggregates revenue by country.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "quality_judge": {
                "status": "passed",
                "score": 0.9,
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
    session.commit()
    return candidate


def test_query_memory_candidates_endpoint_applies_limit(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    database_connection = create_database_connection(client, token, workspace["id"])
    first_candidate = seed_query_memory_candidate(
        session,
        email="ada@example.com",
        workspace_id=workspace["id"],
        database_connection_id=database_connection["id"],
        question="Show revenue by country",
        sql_hash="sql-hash-1",
    )
    second_candidate = seed_query_memory_candidate(
        session,
        email="ada@example.com",
        workspace_id=workspace["id"],
        database_connection_id=database_connection["id"],
        question="Show revenue by category",
        sql_hash="sql-hash-2",
    )

    response = client.get(
        f"/workspaces/{workspace['id']}/query-memory/candidates?limit=1",
        headers=auth_headers(token),
    )

    assert response.status_code == 200, response.text
    candidate_ids = [item["id"] for item in response.json()]
    assert len(candidate_ids) == 1
    assert candidate_ids[0] in {str(first_candidate.id), str(second_candidate.id)}


def test_query_memory_candidate_review_flow(client: TestClient, session: Session) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    database_connection = create_database_connection(client, token, workspace["id"])
    candidate = seed_query_memory_candidate(
        session,
        email="ada@example.com",
        workspace_id=workspace["id"],
        database_connection_id=database_connection["id"],
    )
    assert candidate.user is not None
    assert candidate.chat_session is not None
    assert candidate.assistant_message is not None
    upsert_chat_message_feedback(
        session,
        candidate.user,
        candidate.workspace,
        candidate.chat_session,
        candidate.assistant_message,
        rating=ChatMessageFeedbackRating.POSITIVE,
        reason="correct",
    )
    session.commit()

    list_response = client.get(
        f"/workspaces/{workspace['id']}/query-memory/candidates",
        headers=auth_headers(token),
    )

    assert list_response.status_code == 200, list_response.text
    candidates = list_response.json()
    assert len(candidates) == 1
    assert candidates[0]["id"] == str(candidate.id)
    assert candidates[0]["status"] == "candidate"
    assert candidates[0]["sql_hash"] == "sql-hash-123"
    assert candidates[0]["execution_metadata"] == {
        "columns": ["country", "revenue"],
        "row_count": 1,
        "row_limit": 100,
        "duration_ms": 12,
        "timeout_seconds": 10,
        "timeout_enforced": False,
    }
    assert candidates[0]["embedding_status"] is None
    assert candidates[0]["embedding_error_code"] is None
    assert candidates[0]["feedback_summary"] == {
        "total": 1,
        "positive": 1,
        "negative": 0,
        "neutral": 0,
        "latest_rating": "positive",
        "latest_reason": "correct",
    }
    assert candidates[0]["review_metadata"]["recommendation"] == {
        "recommendation": "approve_candidate",
        "score": 1.0,
        "reasons": [
            "pipeline_answered",
            "execution_succeeded",
            "validation_passed",
            "quality_passed",
            "positive_feedback_present",
        ],
    }

    approval_queue_response = client.get(
        (f"/workspaces/{workspace['id']}/query-memory/candidates?review_filter=approval_candidate"),
        headers=auth_headers(token),
    )
    assert approval_queue_response.status_code == 200, approval_queue_response.text
    assert [item["id"] for item in approval_queue_response.json()] == [str(candidate.id)]

    needs_review_queue_response = client.get(
        f"/workspaces/{workspace['id']}/query-memory/candidates?review_filter=needs_review",
        headers=auth_headers(token),
    )
    assert needs_review_queue_response.status_code == 200, needs_review_queue_response.text
    assert needs_review_queue_response.json() == []

    approved_empty_response = client.get(
        f"/workspaces/{workspace['id']}/query-memory/candidates?status=approved",
        headers=auth_headers(token),
    )
    assert approved_empty_response.status_code == 200, approved_empty_response.text
    assert approved_empty_response.json() == []

    review_response = client.patch(
        f"/workspaces/{workspace['id']}/query-memory/candidates/{candidate.id}",
        json={"status": "approved", "review_note": "Reusable for country revenue."},
        headers=auth_headers(token),
    )

    assert review_response.status_code == 200, review_response.text
    reviewed_candidate = review_response.json()
    assert reviewed_candidate["status"] == "approved"
    assert reviewed_candidate["embedding_status"] == "failed"
    assert reviewed_candidate["embedding_error_code"] == "EmbeddingProviderError"
    assert reviewed_candidate["review_metadata"]["review_note"] == "Reusable for country revenue."
    assert reviewed_candidate["review_metadata"]["reviewed_by_user_id"]
    assert reviewed_candidate["review_metadata"]["reviewed_at"]
    assert reviewed_candidate["review_metadata"]["recommendation"]["recommendation"] == (
        "approve_candidate"
    )

    approved_response = client.get(
        f"/workspaces/{workspace['id']}/query-memory/candidates?status=approved",
        headers=auth_headers(token),
    )
    assert approved_response.status_code == 200, approved_response.text
    assert [item["id"] for item in approved_response.json()] == [str(candidate.id)]

    session.add(
        DatabaseSchemaSnapshot(
            workspace=candidate.workspace,
            database_connection=candidate.database_connection,
            schema_hash="schema-hash-456",
            table_count=1,
            schema_json={"tables": []},
        )
    )
    session.flush()
    approved_needs_review_response = client.get(
        (
            f"/workspaces/{workspace['id']}/query-memory/candidates"
            "?status=approved&review_filter=approved_needs_review"
        ),
        headers=auth_headers(token),
    )
    assert approved_needs_review_response.status_code == 200
    approved_needs_review_candidates = approved_needs_review_response.json()
    assert [item["id"] for item in approved_needs_review_candidates] == [str(candidate.id)]
    assert approved_needs_review_candidates[0]["review_metadata"]["health"]["status"] == (
        "stale_schema"
    )

    audit_log = session.scalar(
        select(AuditLog).where(AuditLog.event_type == "query_memory_candidate.reviewed")
    )
    assert audit_log is not None
    assert audit_log.metadata_json == {
        "query_memory_candidate_id": str(candidate.id),
        "status": "approved",
        "embedding_status": "failed",
    }
    embedding = session.query(QueryMemoryEmbedding).one()
    assert embedding.query_memory_candidate_id == candidate.id
    assert embedding.status.value == "failed"


def test_query_memory_embedding_backfill_retries_failed_embeddings(
    client: TestClient,
    session: Session,
    settings: Settings,
) -> None:
    settings.embedding_provider_type = "fake"
    settings.embedding_dimensions = 4
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    database_connection = create_database_connection(client, token, workspace["id"])
    candidate = seed_query_memory_candidate(
        session,
        email="ada@example.com",
        workspace_id=workspace["id"],
        database_connection_id=database_connection["id"],
    )
    candidate.status = QueryMemoryCandidateStatus.APPROVED
    session.commit()

    response = client.post(
        f"/workspaces/{workspace['id']}/query-memory/embeddings/backfill",
        headers=auth_headers(token),
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "attempted": 1,
        "embedded": 1,
        "failed": 0,
        "skipped": 0,
    }
    embedding = session.query(QueryMemoryEmbedding).one()
    assert embedding.query_memory_candidate_id == candidate.id
    assert embedding.status.value == "embedded"
    audit_log = session.scalar(
        select(AuditLog).where(AuditLog.event_type == "query_memory_embeddings.backfilled")
    )
    assert audit_log is not None
    assert audit_log.metadata_json == {
        "database_connection_id": None,
        "attempted": 1,
        "embedded": 1,
        "failed": 0,
        "limit": 50,
        "skipped": 0,
    }


def test_query_memory_embedding_backfill_refreshes_stale_embeddings(
    client: TestClient,
    session: Session,
    settings: Settings,
) -> None:
    settings.embedding_provider_type = "fake"
    settings.embedding_dimensions = 4
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    database_connection = create_database_connection(client, token, workspace["id"])
    candidate = seed_query_memory_candidate(
        session,
        email="ada@example.com",
        workspace_id=workspace["id"],
        database_connection_id=database_connection["id"],
    )
    candidate.status = QueryMemoryCandidateStatus.APPROVED
    stale_embedding = QueryMemoryEmbedding(
        workspace_id=UUID(workspace["id"]),
        database_connection_id=UUID(database_connection["id"]),
        query_memory_candidate_id=candidate.id,
        embedding_text="old text",
        embedding_json=[0.1, 0.2],
        embedding_provider_type="fake",
        embedding_model="fake-deterministic",
        embedding_dimensions=2,
        status=QueryMemoryEmbeddingStatus.EMBEDDED,
    )
    session.add(stale_embedding)
    session.commit()

    response = client.post(
        f"/workspaces/{workspace['id']}/query-memory/embeddings/backfill",
        headers=auth_headers(token),
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "attempted": 1,
        "embedded": 1,
        "failed": 0,
        "skipped": 0,
    }
    session.refresh(stale_embedding)
    assert stale_embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED
    assert stale_embedding.embedding_dimensions == 4
    assert len(stale_embedding.embedding_json) == 4
    assert stale_embedding.embedding_text != "old text"


def test_query_memory_candidates_require_workspace_access(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "owner@example.com")
    outsider_token = register_and_get_token(client, "outsider@example.com")
    workspace = create_workspace(client, owner_token, "Owner Analytics")
    database_connection = create_database_connection(client, owner_token, workspace["id"])
    seed_query_memory_candidate(
        session,
        email="owner@example.com",
        workspace_id=workspace["id"],
        database_connection_id=database_connection["id"],
    )

    response = client.get(
        f"/workspaces/{workspace['id']}/query-memory/candidates",
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404
