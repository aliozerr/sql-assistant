from __future__ import annotations

import json
from collections.abc import Generator
from datetime import datetime
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.api.routes.chat_messages import build_public_chat_query_metadata
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import (
    AuditLog,
    ChatMessage,
    ChatMessageFeedback,
    ChatSession,
    QueryMemoryCandidate,
)
from sql_assistant.platform.query.query_pipeline_service import QueryPipelineSkeletonResult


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
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    monkeypatch.setenv("VISUALIZATION_PLANNER_ENABLED", "false")
    monkeypatch.setenv("VISUALIZATION_PLANNER_LLM_ENABLED", "false")
    monkeypatch.setenv("VISUALIZATION_PLANNER_MAX_RESULT_ROWS", "5")
    monkeypatch.setenv("VISUALIZATION_PLANNER_MAX_TOKENS", "300")
    monkeypatch.setenv("VISUALIZATION_PLANNER_TIMEOUT_SECONDS", "5")
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        email_from_address=None,
        smtp_host=None,
        visualization_planner_enabled=False,
        visualization_planner_llm_enabled=False,
        visualization_planner_max_result_rows=5,
        visualization_planner_max_tokens=300,
        visualization_planner_timeout_seconds=5,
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
    """Create a workspace and return the response body."""

    response = client.post(
        "/workspaces",
        json={"name": name},
        headers=auth_headers(token),
    )
    return dict(response.json())


def create_chat_session(
    client: TestClient,
    token: str,
    workspace_id: str,
    title: str,
) -> dict[str, str]:
    """Create a chat session and return the response body."""

    response = client.post(
        f"/workspaces/{workspace_id}/sessions",
        json={"title": title},
        headers=auth_headers(token),
    )
    return dict(response.json())


def create_chat_message(
    client: TestClient,
    token: str,
    workspace_id: str,
    chat_session_id: str,
    content: str,
) -> dict[str, str]:
    """Create a chat message and return the response body."""

    response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}/messages",
        json={"content": content},
        headers=auth_headers(token),
    )
    return dict(response.json())


def create_llm_provider_connection(
    client: TestClient,
    token: str,
    workspace_id: str,
    name: str,
) -> dict[str, str]:
    """Create an LLM provider connection and return the response body."""

    response = client.post(
        f"/workspaces/{workspace_id}/llm-providers",
        json={
            "name": name,
            "provider_type": "openai",
            "api_key": "secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )
    return dict(response.json())


def create_database_connection(
    client: TestClient,
    token: str,
    workspace_id: str,
    name: str,
) -> dict[str, str]:
    """Create a database connection and return the response body."""

    response = client.post(
        f"/workspaces/{workspace_id}/database-connections",
        json={
            "name": name,
            "provider_type": "sqlite",
            "database_name": "/tmp/sql-assistant-test.db",
        },
        headers=auth_headers(token),
    )
    return dict(response.json())


def test_create_chat_message_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000"
        "/sessions/00000000-0000-0000-0000-000000000000/messages",
        json={"content": "Show revenue"},
    )

    assert response.status_code == 401


def test_create_chat_message_returns_user_message(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        json={"content": "  Show revenue by country  "},
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["workspace_id"] == workspace["id"]
    assert body["chat_session_id"] == chat_session["id"]
    assert body["role"] == "user"
    assert body["content"] == "Show revenue by country"
    assert body["metadata"] == {}
    assert body["created_at"]
    assert body["updated_at"]


def test_create_chat_message_rejects_blank_content(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        json={"content": ""},
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_create_chat_message_rejects_whitespace_content(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        json={"content": "   "},
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_create_chat_message_returns_404_for_other_users_session(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    first_workspace = create_workspace(client, first_token, "Ada Analytics")
    second_workspace = create_workspace(client, second_token, "Grace Analytics")
    other_chat_session = create_chat_session(
        client,
        second_token,
        second_workspace["id"],
        "Other",
    )

    response = client.post(
        f"/workspaces/{first_workspace['id']}/sessions/{other_chat_session['id']}/messages",
        json={"content": "Show revenue"},
        headers=auth_headers(first_token),
    )

    assert response.status_code == 404


def test_list_chat_messages_returns_current_user_session_messages(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    first_workspace = create_workspace(client, first_token, "Ada Analytics")
    second_workspace = create_workspace(client, second_token, "Grace Analytics")
    first_chat_session = create_chat_session(
        client,
        first_token,
        first_workspace["id"],
        "Revenue",
    )
    second_chat_session = create_chat_session(
        client,
        second_token,
        second_workspace["id"],
        "Other",
    )
    create_chat_message(
        client,
        first_token,
        first_workspace["id"],
        first_chat_session["id"],
        "First",
    )
    create_chat_message(
        client,
        first_token,
        first_workspace["id"],
        first_chat_session["id"],
        "Second",
    )
    create_chat_message(
        client,
        second_token,
        second_workspace["id"],
        second_chat_session["id"],
        "Other",
    )

    response = client.get(
        f"/workspaces/{first_workspace['id']}/sessions/{first_chat_session['id']}/messages",
        headers=auth_headers(first_token),
    )

    assert response.status_code == 200
    assert [message["content"] for message in response.json()] == ["First", "Second"]


def test_list_chat_messages_rejects_workspace_non_member(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")
    chat_session = create_chat_session(client, first_token, workspace["id"], "Revenue")

    response = client.get(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404


def test_clear_chat_messages_deletes_session_messages_and_logs_audit(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    create_chat_message(client, token, workspace["id"], chat_session["id"], "First")
    create_chat_message(client, token, workspace["id"], chat_session["id"], "Second")

    response = client.delete(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        headers=auth_headers(token),
    )
    list_response = client.get(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        headers=auth_headers(token),
    )

    assert response.status_code == 204
    assert list_response.json() == []
    audit_log = session.query(AuditLog).filter_by(event_type="chat_session.messages_cleared").one()
    assert audit_log.metadata_json == {
        "chat_session_id": chat_session["id"],
        "deleted_message_count": 2,
    }


def test_clear_chat_messages_rejects_workspace_non_member(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")
    chat_session = create_chat_session(client, first_token, workspace["id"], "Revenue")

    response = client.delete(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404


def test_ask_chat_question_persists_user_and_pipeline_assistant_messages(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run_sql_pipeline_skeleton(**kwargs: object) -> QueryPipelineSkeletonResult:
        pipeline_session = kwargs["platform_session"]
        assert isinstance(pipeline_session, Session)
        assert pipeline_session.in_transaction()
        assert kwargs["user"] is not None
        assert kwargs["chat_session"] is not None
        return QueryPipelineSkeletonResult(
            assistant_content="TR has 120 revenue.",
            metadata={
                "query_pipeline_status": "answered",
                "schema_hash": "schema-hash-123",
                "sql_generation": {
                    "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                    "sql_hash": "sql-hash-123",
                    "confidence": 0.82,
                    "explanation": "Aggregates revenue by country.",
                },
                "sql_validation": {"is_valid": True, "errors": []},
                "data_access_policy": {
                    "status": "allowed",
                    "violations": [],
                    "rule_count": 1,
                },
                "sql_execution_status": "succeeded",
                "sql_execution": {
                    "columns": ["country", "revenue"],
                    "rows": [{"country": "TR", "revenue": 120}],
                    "row_count": 1,
                    "row_limit": 100,
                    "duration_ms": 12,
                    "timeout_seconds": 10,
                    "timeout_enforced": False,
                },
                "answer_synthesis_status": "succeeded",
                "llm_judge": {
                    "status": "passed",
                    "score": 0.91,
                    "question_sql_alignment": "passed",
                    "result_answer_alignment": "passed",
                    "memory_usage_alignment": "not_applicable",
                    "issues": [],
                    "summary": "The SQL and answer are grounded.",
                    "recommended_action": "allow_review",
                },
                "visualization": {
                    "status": "chart",
                    "chart_type": "bar",
                    "confidence": 0.86,
                    "title": "Revenue by country",
                    "reason": "The result compares revenue by country.",
                    "encoding": {
                        "x": {"field": "country", "type": "nominal"},
                        "y": {"field": "revenue", "type": "quantitative"},
                    },
                    "sort": {"field": "revenue", "direction": "descending"},
                    "limits": {"max_categories": 10},
                    "validation_warnings": [],
                    "fallback_reason": None,
                },
            },
        )

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fake_run_sql_pipeline_skeleton,
    )
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    llm_connection = create_llm_provider_connection(client, token, workspace["id"], "OpenAI")
    database_connection = create_database_connection(client, token, workspace["id"], "SQLite")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "  Show revenue by country  ",
            "llm_provider_connection_id": llm_connection["id"],
            "database_connection_id": database_connection["id"],
        },
        headers=auth_headers(token),
    )
    list_response = client.get(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["user_message"]["role"] == "user"
    assert body["user_message"]["content"] == "Show revenue by country"
    assert body["user_message"]["metadata"] == {
        "llm_provider_connection_id": llm_connection["id"],
        "database_connection_id": database_connection["id"],
        "query_pipeline_status": "pending",
    }
    assert body["assistant_message"]["role"] == "assistant"
    assert body["assistant_message"]["content"] == "TR has 120 revenue."
    assistant_metadata = dict(body["assistant_message"]["metadata"])
    # The route records the total end-to-end response time; assert it is present
    # and non-negative, then drop it so the rest can be compared exactly.
    pipeline_latency_ms = assistant_metadata.pop("pipeline_latency_ms")
    assert isinstance(pipeline_latency_ms, int) and pipeline_latency_ms >= 0
    assert assistant_metadata == {
        "llm_provider_connection_id": llm_connection["id"],
        "database_connection_id": database_connection["id"],
        "query_pipeline_status": "answered",
        "schema_hash": "schema-hash-123",
        "sql_generation": {
            "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
            "sql_hash": "sql-hash-123",
            "confidence": 0.82,
            "explanation": "Aggregates revenue by country.",
        },
        "sql_validation": {"is_valid": True, "errors": []},
        "data_access_policy": {
            "status": "allowed",
            "violations": [],
            "rule_count": 1,
        },
        "sql_execution_status": "succeeded",
        "sql_execution": {
            "columns": ["country", "revenue"],
            "rows": [{"country": "TR", "revenue": 120}],
            "row_count": 1,
            "row_limit": 100,
            "duration_ms": 12,
            "timeout_seconds": 10,
            "timeout_enforced": False,
        },
        "answer_synthesis_status": "succeeded",
        "llm_judge": {
            "status": "passed",
            "score": 0.91,
            "question_sql_alignment": "passed",
            "result_answer_alignment": "passed",
            "memory_usage_alignment": "not_applicable",
            "issues": [],
            "summary": "The SQL and answer are grounded.",
            "recommended_action": "allow_review",
        },
        "visualization": {
            "status": "chart",
            "chart_type": "bar",
            "confidence": 0.86,
            "title": "Revenue by country",
            "reason": "The result compares revenue by country.",
            "encoding": {
                "x": {"field": "country", "type": "nominal"},
                "y": {"field": "revenue", "type": "quantitative"},
            },
            "sort": {"field": "revenue", "direction": "descending"},
            "limits": {"max_categories": 10},
            "validation_warnings": [],
            "fallback_reason": None,
        },
    }
    audit_log = session.query(AuditLog).filter_by(event_type="chat_query.completed").one()
    query_memory_candidate = session.query(QueryMemoryCandidate).one()
    assert audit_log.metadata_json == {
        "user_message_id": body["user_message"]["id"],
        "assistant_message_id": body["assistant_message"]["id"],
        "llm_provider_connection_id": llm_connection["id"],
        "database_connection_id": database_connection["id"],
        "query_pipeline_status": "answered",
        "data_access_policy_status": "allowed",
        "generated_sql_hash": "sql-hash-123",
        "validation_status": True,
        "execution_status": "succeeded",
        "duration_ms": 12,
        "row_count": 1,
        "llm_judge_status": "passed",
        "llm_judge_score": 0.91,
        "llm_judge_recommended_action": "allow_review",
        "visualization_status": "chart",
        "visualization_chart_type": "bar",
        "visualization_confidence": 0.86,
        "visualization_fallback_reason": None,
        "query_memory_candidate_id": str(query_memory_candidate.id),
    }
    assert query_memory_candidate.question == "Show revenue by country"
    assert query_memory_candidate.sql_hash == "sql-hash-123"
    assert query_memory_candidate.schema_hash == "schema-hash-123"
    assert query_memory_candidate.execution_metadata_json == {
        "columns": ["country", "revenue"],
        "row_count": 1,
        "row_limit": 100,
        "duration_ms": 12,
        "timeout_seconds": 10,
        "timeout_enforced": False,
    }
    assert [message["role"] for message in list_response.json()] == ["user", "assistant"]


def test_ask_chat_question_returns_clarification_message(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clarifying_question = "Which date column should I use — order_date or ship_date?"

    def fake_run_sql_pipeline_skeleton(**_kwargs: object) -> QueryPipelineSkeletonResult:
        return QueryPipelineSkeletonResult(
            assistant_content=clarifying_question,
            metadata={
                "query_pipeline_status": "needs_clarification",
                "schema_hash": "schema-hash-123",
                "schema_source": "snapshot",
                "sql_execution_status": "not_started",
                "clarification": {
                    "question": clarifying_question,
                    "reason": "orders has both order_date and ship_date.",
                },
            },
        )

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fake_run_sql_pipeline_skeleton,
    )
    token = register_and_get_token(client, "clarify@example.com")
    workspace = create_workspace(client, token, "Clarify Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    llm_connection = create_llm_provider_connection(client, token, workspace["id"], "OpenAI")
    database_connection = create_database_connection(client, token, workspace["id"], "SQLite")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "son ayki satışlar",
            "llm_provider_connection_id": llm_connection["id"],
            "database_connection_id": database_connection["id"],
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    body = response.json()
    assistant_metadata = dict(body["assistant_message"]["metadata"])
    assistant_metadata.pop("pipeline_latency_ms")
    assert body["assistant_message"]["content"] == clarifying_question
    assert assistant_metadata["query_pipeline_status"] == "needs_clarification"
    assert assistant_metadata["clarification"] == {
        "question": clarifying_question,
        "reason": "orders has both order_date and ship_date.",
    }
    # A clarification turn never seeds a query-memory candidate...
    assert session.query(QueryMemoryCandidate).count() == 0
    # ...and the audit log records the truthful, non-answered pipeline status.
    audit_log = session.query(AuditLog).filter_by(event_type="chat_query.completed").one()
    assert audit_log.metadata_json["query_pipeline_status"] == "needs_clarification"
    assert audit_log.metadata_json["generated_sql_hash"] is None
    assert audit_log.metadata_json["execution_status"] == "not_started"
    assert audit_log.metadata_json["query_memory_candidate_id"] is None


def test_ask_chat_question_does_not_commit_orphan_user_message_on_pipeline_error(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run_sql_pipeline_skeleton(**_kwargs: object) -> QueryPipelineSkeletonResult:
        raise RuntimeError("pipeline exploded")

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fake_run_sql_pipeline_skeleton,
    )
    token = register_and_get_token(client, "orphan@example.com")
    workspace = create_workspace(client, token, "Orphan Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    llm_connection = create_llm_provider_connection(client, token, workspace["id"], "OpenAI")
    database_connection = create_database_connection(client, token, workspace["id"], "SQLite")

    with pytest.raises(RuntimeError, match="pipeline exploded"):
        client.post(
            f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
            json={
                "question": "Show revenue by country",
                "llm_provider_connection_id": llm_connection["id"],
                "database_connection_id": database_connection["id"],
            },
            headers=auth_headers(token),
        )

    session.rollback()

    assert session.query(ChatMessage).count() == 0
    assert session.query(AuditLog).filter_by(event_type="chat_query.completed").count() == 0


def test_ask_chat_question_rejects_expensive_question_before_pipeline(
    client: TestClient,
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_if_pipeline_runs(**_kwargs: object) -> QueryPipelineSkeletonResult:
        raise AssertionError("pipeline should not run for oversized questions")

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fail_if_pipeline_runs,
    )
    settings.chat_question_max_chars = 10
    token = register_and_get_token(client, "guard@example.com")
    workspace = create_workspace(client, token, "Guard Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    llm_connection = create_llm_provider_connection(client, token, workspace["id"], "OpenAI")
    database_connection = create_database_connection(client, token, workspace["id"], "SQLite")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "x" * 11,
            "llm_provider_connection_id": llm_connection["id"],
            "database_connection_id": database_connection["id"],
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "question exceeds the configured character limit."
    assert session.query(ChatMessage).count() == 0
    assert session.query(AuditLog).filter_by(event_type="chat_query.completed").count() == 0


def test_upsert_chat_message_feedback_records_audit_and_updates_existing_feedback(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_run_sql_pipeline_skeleton(**_kwargs: object) -> QueryPipelineSkeletonResult:
        return QueryPipelineSkeletonResult(
            assistant_content="TR has 120 revenue.",
            metadata={
                "query_pipeline_status": "answered",
                "sql_generation": {
                    "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                    "sql_hash": "sql-hash-123",
                    "confidence": 0.82,
                    "explanation": "Aggregates revenue by country.",
                },
                "sql_validation": {"is_valid": True, "errors": []},
                "sql_execution_status": "succeeded",
                "sql_execution": {
                    "columns": ["country", "revenue"],
                    "rows": [{"country": "TR", "revenue": 120}],
                    "row_count": 1,
                    "row_limit": 100,
                    "duration_ms": 12,
                    "timeout_seconds": 10,
                    "timeout_enforced": False,
                },
                "answer_synthesis_status": "succeeded",
            },
        )

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fake_run_sql_pipeline_skeleton,
    )
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    llm_connection = create_llm_provider_connection(client, token, workspace["id"], "OpenAI")
    database_connection = create_database_connection(client, token, workspace["id"], "SQLite")
    ask_response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "Show revenue by country",
            "llm_provider_connection_id": llm_connection["id"],
            "database_connection_id": database_connection["id"],
        },
        headers=auth_headers(token),
    )
    assistant_message_id = ask_response.json()["assistant_message"]["id"]
    old_session_updated_at = datetime(2026, 1, 1)
    chat_session_model = session.get(ChatSession, UUID(chat_session["id"]))
    assert chat_session_model is not None
    chat_session_model.updated_at = old_session_updated_at
    session.flush()

    create_response = client.put(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}"
        f"/messages/{assistant_message_id}/feedback",
        json={"rating": "positive", "reason": "correct", "metadata": {"source": "test"}},
        headers=auth_headers(token),
    )
    get_response = client.get(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}"
        f"/messages/{assistant_message_id}/feedback",
        headers=auth_headers(token),
    )
    update_response = client.put(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}"
        f"/messages/{assistant_message_id}/feedback",
        json={"rating": "negative", "reason": "wrong_data"},
        headers=auth_headers(token),
    )
    messages_response = client.get(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
        headers=auth_headers(token),
    )

    assert create_response.status_code == 200, create_response.text
    assert get_response.status_code == 200, get_response.text
    assert update_response.status_code == 200, update_response.text
    assert messages_response.status_code == 200, messages_response.text
    created_feedback = create_response.json()
    updated_feedback = update_response.json()
    assert created_feedback["id"] == updated_feedback["id"]
    assert created_feedback["rating"] == "positive"
    assert created_feedback["reason"] == "correct"
    assert created_feedback["metadata"] == {"source": "test"}
    assert get_response.json()["id"] == created_feedback["id"]
    assert updated_feedback["rating"] == "negative"
    assert updated_feedback["reason"] == "wrong_data"
    assert updated_feedback["metadata"] == {}
    listed_assistant_message = messages_response.json()[1]
    assert listed_assistant_message["id"] == assistant_message_id
    assert listed_assistant_message["metadata"]["user_feedback"] == {
        "feedback_id": created_feedback["id"],
        "rating": "negative",
        "reason": "wrong_data",
    }
    session.refresh(chat_session_model)
    assert chat_session_model.updated_at > old_session_updated_at
    assert session.query(ChatMessageFeedback).count() == 1

    feedback_audit_logs = (
        session.query(AuditLog)
        .filter_by(event_type="chat_message.feedback_recorded")
        .order_by(AuditLog.created_at)
        .all()
    )
    assert [audit_log.metadata_json["rating"] for audit_log in feedback_audit_logs] == [
        "positive",
        "negative",
    ]
    assert feedback_audit_logs[-1].metadata_json == {
        "chat_session_id": chat_session["id"],
        "chat_message_id": assistant_message_id,
        "rating": "negative",
        "reason_present": True,
    }


def test_chat_message_feedback_rejects_user_messages(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    user_message = create_chat_message(
        client,
        token,
        workspace["id"],
        chat_session["id"],
        "Show revenue",
    )

    response = client.put(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}"
        f"/messages/{user_message['id']}/feedback",
        json={"rating": "positive", "reason": "correct"},
        headers=auth_headers(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Assistant message was not found."


def test_ask_chat_question_rejects_blank_question(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
    llm_connection = create_llm_provider_connection(client, token, workspace["id"], "OpenAI")
    database_connection = create_database_connection(client, token, workspace["id"], "SQLite")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "   ",
            "llm_provider_connection_id": llm_connection["id"],
            "database_connection_id": database_connection["id"],
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_ask_chat_question_rejects_provider_from_another_workspace(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    first_workspace = create_workspace(client, first_token, "Ada Analytics")
    second_workspace = create_workspace(client, second_token, "Grace Analytics")
    chat_session = create_chat_session(client, first_token, first_workspace["id"], "Revenue")
    other_llm_connection = create_llm_provider_connection(
        client,
        second_token,
        second_workspace["id"],
        "OpenAI",
    )
    database_connection = create_database_connection(
        client,
        first_token,
        first_workspace["id"],
        "SQLite",
    )

    response = client.post(
        f"/workspaces/{first_workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "Show revenue",
            "llm_provider_connection_id": other_llm_connection["id"],
            "database_connection_id": database_connection["id"],
        },
        headers=auth_headers(first_token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "LLM provider connection was not found."


def test_ask_chat_question_rejects_database_from_another_workspace(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    first_workspace = create_workspace(client, first_token, "Ada Analytics")
    second_workspace = create_workspace(client, second_token, "Grace Analytics")
    chat_session = create_chat_session(client, first_token, first_workspace["id"], "Revenue")
    llm_connection = create_llm_provider_connection(
        client,
        first_token,
        first_workspace["id"],
        "OpenAI",
    )
    other_database_connection = create_database_connection(
        client,
        second_token,
        second_workspace["id"],
        "SQLite",
    )

    response = client.post(
        f"/workspaces/{first_workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "Show revenue",
            "llm_provider_connection_id": llm_connection["id"],
            "database_connection_id": other_database_connection["id"],
        },
        headers=auth_headers(first_token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Database connection was not found."


def test_build_public_chat_query_metadata_redacts_raw_parse_error() -> None:
    public_metadata = build_public_chat_query_metadata(
        {
            "query_pipeline_status": "parse_failed",
            "parse_error": "ValueError: unexpected token at 0xfeed in provider payload",
        }
    )

    # The raw exception text must not reach the client; only the presence of a
    # parse failure is kept so the UI can still render its fixed badge.
    assert public_metadata["parse_error"] == "parse_failed"
    assert "unexpected token" not in str(public_metadata)
    assert public_metadata["query_pipeline_status"] == "parse_failed"


def test_ask_chat_question_stream_emits_phases_and_persists_messages(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A file-based engine lets the streaming worker thread open its own
    # connection (StaticPool would force one shared in-memory connection and
    # deadlock against the still-open request session).
    database_path = tmp_path / "stream-routes.db"
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    emitted_phases = ["schema", "memory", "sql_generation", "executing", "answer"]

    def fake_run_sql_pipeline_skeleton(**kwargs: object) -> QueryPipelineSkeletonResult:
        on_phase = kwargs["on_phase"]
        assert callable(on_phase)
        for phase in emitted_phases:
            on_phase(phase)
        return QueryPipelineSkeletonResult(
            assistant_content="Streamed revenue answer.",
            metadata={"query_pipeline_status": "answered"},
        )

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fake_run_sql_pipeline_skeleton,
    )

    app = create_app()

    def override_db_session() -> Generator[Session]:
        with session_factory() as db_session:
            yield db_session

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_settings] = lambda: settings

    try:
        with TestClient(app) as client:
            token = register_and_get_token(client, "stream@example.com")
            workspace = create_workspace(client, token, "Stream Analytics")
            chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
            llm_connection = create_llm_provider_connection(
                client, token, workspace["id"], "OpenAI"
            )
            database_connection = create_database_connection(
                client, token, workspace["id"], "SQLite"
            )

            phases: list[str] = []
            done_event: dict[str, object] | None = None
            with client.stream(
                "POST",
                f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask/stream",
                json={
                    "question": "  Show revenue by country  ",
                    "llm_provider_connection_id": llm_connection["id"],
                    "database_connection_id": database_connection["id"],
                },
                headers=auth_headers(token),
            ) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("application/x-ndjson")
                for line in response.iter_lines():
                    if not line:
                        continue
                    event = json.loads(line)
                    if event["type"] == "phase":
                        phases.append(event["phase"])
                    elif event["type"] == "done":
                        done_event = event

            assert phases == emitted_phases
            assert done_event is not None
            assert done_event["user_message"]["role"] == "user"  # type: ignore[index]
            assert done_event["user_message"]["content"] == "Show revenue by country"  # type: ignore[index]
            assert done_event["assistant_message"]["role"] == "assistant"  # type: ignore[index]
            assert (
                done_event["assistant_message"]["content"]  # type: ignore[index]
                == "Streamed revenue answer."
            )

            list_response = client.get(
                f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/messages",
                headers=auth_headers(token),
            )
            assert list_response.status_code == 200
            messages = list_response.json()
            assert [message["role"] for message in messages] == ["user", "assistant"]
            assert messages[1]["content"] == "Streamed revenue answer."
            assert messages[1]["metadata"]["query_pipeline_status"] == "answered"
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def test_ask_chat_question_stream_surfaces_clarification(
    settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    database_path = tmp_path / "stream-clarification.db"
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)

    clarifying_question = "Which metric did you mean — revenue or units sold?"
    emitted_phases = ["schema", "memory", "sql_generation", "clarification"]

    def fake_run_sql_pipeline_skeleton(**kwargs: object) -> QueryPipelineSkeletonResult:
        on_phase = kwargs["on_phase"]
        assert callable(on_phase)
        for phase in emitted_phases:
            on_phase(phase)
        return QueryPipelineSkeletonResult(
            assistant_content=clarifying_question,
            metadata={
                "query_pipeline_status": "needs_clarification",
                "sql_execution_status": "not_started",
                "clarification": {"question": clarifying_question, "reason": None},
            },
        )

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fake_run_sql_pipeline_skeleton,
    )

    app = create_app()

    def override_db_session() -> Generator[Session]:
        with session_factory() as db_session:
            yield db_session

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_settings] = lambda: settings

    try:
        with TestClient(app) as client:
            token = register_and_get_token(client, "stream-clarify@example.com")
            workspace = create_workspace(client, token, "Stream Analytics")
            chat_session = create_chat_session(client, token, workspace["id"], "Revenue")
            llm_connection = create_llm_provider_connection(
                client, token, workspace["id"], "OpenAI"
            )
            database_connection = create_database_connection(
                client, token, workspace["id"], "SQLite"
            )

            phases: list[str] = []
            done_event: dict[str, object] | None = None
            with client.stream(
                "POST",
                f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask/stream",
                json={
                    "question": "son ayki satışlar",
                    "llm_provider_connection_id": llm_connection["id"],
                    "database_connection_id": database_connection["id"],
                },
                headers=auth_headers(token),
            ) as response:
                assert response.status_code == 200
                for line in response.iter_lines():
                    if not line:
                        continue
                    event = json.loads(line)
                    if event["type"] == "phase":
                        phases.append(event["phase"])
                    elif event["type"] == "done":
                        done_event = event

            # The distinct clarification phase is streamed, and the persisted
            # assistant message carries the clarification metadata.
            assert "clarification" in phases
            assert done_event is not None
            assistant_message = done_event["assistant_message"]  # type: ignore[index]
            assert assistant_message["content"] == clarifying_question
            assert (
                assistant_message["metadata"]["query_pipeline_status"] == "needs_clarification"
            )
            assert assistant_message["metadata"]["clarification"] == {
                "question": clarifying_question,
                "reason": None,
            }
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
