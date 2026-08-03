from __future__ import annotations

from collections.abc import Generator
from hashlib import sha256

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.models import AuditLog, ChatMessage
from sql_assistant.platform.query.chat_sql_rerun_service import resolve_rerun_row_limit
from sql_assistant.platform.query.query_execution_service import ReadOnlyQueryExecutionResult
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
def settings() -> Settings:
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        email_from_address=None,
        smtp_host=None,
    )


@pytest.fixture
def client(session: Session, settings: Settings) -> Generator[TestClient]:
    app = create_app()

    def override_db_session() -> Generator[Session]:
        yield session

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_settings] = lambda: settings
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


def create_answered_assistant_message(
    client: TestClient,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
) -> dict[str, str]:
    """Ask a question with a stubbed pipeline and return the chat context ids."""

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
                    "row_limit": 20,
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
    workspace = client.post(
        "/workspaces",
        json={"name": "Rerun Analytics"},
        headers=auth_headers(token),
    ).json()
    chat_session = client.post(
        f"/workspaces/{workspace['id']}/sessions",
        json={"title": "Revenue"},
        headers=auth_headers(token),
    ).json()
    llm_connection = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    ).json()
    database_connection = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={"name": "SQLite", "provider_type": "sqlite", "database_name": ":memory:"},
        headers=auth_headers(token),
    ).json()
    ask_response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "Show revenue by country",
            "llm_provider_connection_id": llm_connection["id"],
            "database_connection_id": database_connection["id"],
        },
        headers=auth_headers(token),
    )
    assert ask_response.status_code == 201, ask_response.text
    return {
        "workspace_id": workspace["id"],
        "chat_session_id": chat_session["id"],
        "assistant_message_id": ask_response.json()["assistant_message"]["id"],
        "user_message_id": ask_response.json()["user_message"]["id"],
        "database_connection_id": database_connection["id"],
    }


def rerun_url(context: dict[str, str]) -> str:
    """Build the rerun-sql endpoint URL for a prepared chat context."""

    return (
        f"/workspaces/{context['workspace_id']}"
        f"/sessions/{context['chat_session_id']}"
        f"/messages/{context['assistant_message_id']}/rerun-sql"
    )


def stub_rerun_schema_and_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stub schema discovery and read-only execution for the rerun service."""

    def fake_execute_readonly_query(*_args: object, **kwargs: object) -> object:
        return ReadOnlyQueryExecutionResult(
            columns=["country", "revenue"],
            rows=[
                {"country": "TR", "revenue": 120},
                {"country": "US", "revenue": 90},
            ],
            row_count=2,
            duration_ms=7,
            row_limit=int(kwargs.get("row_limit", 20)),  # type: ignore[call-overload]
            timeout_seconds=int(kwargs.get("timeout_seconds", 10)),  # type: ignore[call-overload]
            timeout_enforced=False,
        )

    monkeypatch.setattr(
        "sql_assistant.platform.metadata.schema_snapshot_service.try_discover_database_schema",
        lambda *_args, **_kwargs: (
            DatabaseSchemaMetadata(
                tables=[
                    DatabaseTableMetadata(
                        name="orders",
                        columns=[
                            DatabaseColumnMetadata(
                                name="country",
                                data_type="text",
                                is_nullable=False,
                            ),
                            DatabaseColumnMetadata(
                                name="revenue",
                                data_type="numeric",
                                is_nullable=False,
                            ),
                        ],
                    )
                ]
            ),
            None,
        ),
    )
    monkeypatch.setattr(
        "sql_assistant.platform.query.chat_sql_rerun_service.execute_readonly_query",
        fake_execute_readonly_query,
    )


def test_rerun_sql_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000"
        "/sessions/00000000-0000-0000-0000-000000000000"
        "/messages/00000000-0000-0000-0000-000000000000/rerun-sql",
        json={"sql": "SELECT 1"},
    )

    assert response.status_code == 401


def test_rerun_sql_rejects_non_select_statement(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)

    response = client.post(
        rerun_url(context),
        json={"sql": "DELETE FROM orders"},
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert "Only read-only SELECT-style queries are allowed." in response.json()["detail"]


def test_rerun_sql_rejects_forbidden_expression(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)

    response = client.post(
        rerun_url(context),
        json={"sql": "SELECT pg_sleep(10)"},
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert "Forbidden SQL function(s): pg_sleep" in response.json()["detail"]


def test_rerun_sql_rejects_multiple_statements(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)

    response = client.post(
        rerun_url(context),
        json={"sql": "SELECT 1; SELECT 2"},
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert "Exactly one SQL statement is allowed." in response.json()["detail"]


def test_rerun_sql_rejects_unknown_table_before_execution(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)
    execution_calls: list[str] = []

    monkeypatch.setattr(
        "sql_assistant.platform.metadata.schema_snapshot_service.try_discover_database_schema",
        lambda *_args, **_kwargs: (DatabaseSchemaMetadata(tables=[]), None),
    )

    def track_execution(*_args: object, **_kwargs: object) -> object:
        execution_calls.append("executed")
        raise AssertionError("unknown-schema SQL must not execute")

    monkeypatch.setattr(
        "sql_assistant.platform.query.chat_sql_rerun_service.execute_readonly_query",
        track_execution,
    )

    response = client.post(
        rerun_url(context),
        json={"sql": "SELECT * FROM unknown_orders"},
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Unknown table referenced: unknown_orders"
    assert execution_calls == []


def test_rerun_sql_rejects_other_users_session(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    intruder_token = register_and_get_token(client, "grace@example.com")
    context = create_answered_assistant_message(client, owner_token, monkeypatch)

    response = client.post(
        rerun_url(context),
        json={"sql": "SELECT 1"},
        headers=auth_headers(intruder_token),
    )

    assert response.status_code == 404


def test_rerun_sql_rejects_user_message_target(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)

    response = client.post(
        f"/workspaces/{context['workspace_id']}"
        f"/sessions/{context['chat_session_id']}"
        f"/messages/{context['user_message_id']}/rerun-sql",
        json={"sql": "SELECT 1"},
        headers=auth_headers(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Assistant message was not found."


def test_rerun_sql_rejects_assistant_message_without_generated_sql(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)
    message = session.query(ChatMessage).filter_by(role="assistant").one()
    message.metadata_json = {"query_pipeline_status": "no_sql"}
    session.flush()

    response = client.post(
        rerun_url(context),
        json={"sql": "SELECT 1"},
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "The target message does not contain generated SQL."


def test_rerun_sql_persists_user_edited_assistant_message_and_audit_log(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)
    stub_rerun_schema_and_execution(monkeypatch)
    edited_sql = (
        "SELECT country, SUM(revenue) AS revenue FROM orders "
        "GROUP BY country ORDER BY revenue DESC"
    )

    response = client.post(
        rerun_url(context),
        json={"sql": f"  {edited_sql}  "},
        headers=auth_headers(token),
    )
    list_response = client.get(
        f"/workspaces/{context['workspace_id']}"
        f"/sessions/{context['chat_session_id']}/messages",
        headers=auth_headers(token),
    )

    assert response.status_code == 201, response.text
    body = response.json()["assistant_message"]
    assert body["role"] == "assistant"
    assert body["content"] == "Ran the edited SQL and returned 2 rows."
    expected_sql_hash = sha256(edited_sql.encode("utf-8")).hexdigest()
    metadata = body["metadata"]
    assert metadata["sql_source"] == "user_edited"
    assert metadata["source_message_id"] == context["assistant_message_id"]
    assert metadata["database_connection_id"] == context["database_connection_id"]
    assert metadata["query_pipeline_status"] == "answered"
    assert metadata["sql_generation"]["sql"] == edited_sql
    assert metadata["sql_generation"]["sql_hash"] == expected_sql_hash
    assert metadata["sql_validation"] == {"is_valid": True, "errors": []}
    assert metadata["sql_execution_status"] == "succeeded"
    assert metadata["sql_execution"] == {
        "columns": ["country", "revenue"],
        "rows": [
            {"country": "TR", "revenue": 120},
            {"country": "US", "revenue": 90},
        ],
        "row_count": 2,
        # The rerun preserves the source message's pipeline row limit.
        "row_limit": 20,
        "duration_ms": 7,
        # The stub echoes the timeout it received: the settings default.
        "timeout_seconds": 15,
        "timeout_enforced": False,
    }
    assert metadata["query_safety"]["status"] in {"passed", "warning"}

    messages = list_response.json()
    assert [message["role"] for message in messages] == ["user", "assistant", "assistant"]
    assert messages[-1]["id"] == body["id"]

    audit_log = session.query(AuditLog).filter_by(event_type="chat_query.sql_rerun").one()
    assert audit_log.metadata_json == {
        "source_message_id": context["assistant_message_id"],
        "assistant_message_id": body["id"],
        "database_connection_id": context["database_connection_id"],
        "sql_source": "user_edited",
        "query_pipeline_status": "answered",
        "executed_sql_hash": expected_sql_hash,
        "validation_status": True,
        "query_safety_status": audit_log.metadata_json["query_safety_status"],
        "data_access_policy_status": "not_applicable",
        "execution_status": "succeeded",
        "duration_ms": 7,
        "row_count": 2,
    }


def test_rerun_sql_executes_real_readonly_query(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)

    response = client.post(
        rerun_url(context),
        json={"sql": "SELECT 1 AS n"},
        headers=auth_headers(token),
    )

    assert response.status_code == 201, response.text
    metadata = response.json()["assistant_message"]["metadata"]
    assert metadata["sql_source"] == "user_edited"
    assert metadata["sql_execution"]["columns"] == ["n"]
    assert metadata["sql_execution"]["rows"] == [{"n": 1}]
    assert metadata["sql_execution"]["row_count"] == 1


def test_rerun_sql_rejects_blank_sql(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    context = create_answered_assistant_message(client, token, monkeypatch)

    response = client.post(
        rerun_url(context),
        json={"sql": "   "},
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_resolve_rerun_row_limit_prefers_bounded_source_row_limit() -> None:
    assert resolve_rerun_row_limit({"sql_execution": {"row_limit": 50}}) == 50
    assert resolve_rerun_row_limit({"sql_execution": {"row_limit": 100000}}) == 100
    assert resolve_rerun_row_limit({"sql_execution": {"row_limit": 0}}) == 1
    assert resolve_rerun_row_limit({"sql_execution": {"row_limit": True}}) == 20
    assert resolve_rerun_row_limit({"sql_execution": {}}) == 20
    assert resolve_rerun_row_limit({}) == 20
