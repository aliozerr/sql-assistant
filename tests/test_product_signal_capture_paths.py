"""Integration tests for product-signal capture at each route surface.

Uses the same monkey-patched pipeline harness as ``test_chat_sql_rerun_routes``
so we exercise the real ``/ask`` and ``/rerun-sql`` routes end-to-end while
recording just the signals under test.
"""

from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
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
from sql_assistant.platform.models import ChatMessage, ProductSignal, ProductSignalType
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

    def override_settings() -> Settings:
        return settings

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_settings] = override_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _register(client: TestClient, email: str) -> str:
    register_response = client.post(
        "/auth/register",
        json={"email": email, "password": "Correct-password1!"},
    )
    assert register_response.status_code == 201
    verification_code = register_response.json()["email_verification_code"]
    verify_response = client.post(
        "/auth/verify-email",
        json={"email": email, "code": verification_code},
    )
    return str(verify_response.json()["access_token"])


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _bootstrap_workspace(
    client: TestClient, token: str
) -> tuple[str, str, str, str]:
    workspace = client.post(
        "/workspaces", json={"name": "Ada Analytics"}, headers=_auth(token)
    ).json()
    chat_session = client.post(
        f"/workspaces/{workspace['id']}/sessions",
        json={"title": "Session"},
        headers=_auth(token),
    ).json()
    llm_connection = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "secret",
            "default_model": "gpt-4.1",
        },
        headers=_auth(token),
    ).json()
    database_connection = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={"name": "SQLite", "provider_type": "sqlite", "database_name": ":memory:"},
        headers=_auth(token),
    ).json()
    return (
        str(workspace["id"]),
        str(chat_session["id"]),
        str(llm_connection["id"]),
        str(database_connection["id"]),
    )


def _stub_pipeline(
    monkeypatch: pytest.MonkeyPatch, result: QueryPipelineSkeletonResult
) -> None:
    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        lambda **_kwargs: result,
    )


def _stub_rerun_execution(monkeypatch: pytest.MonkeyPatch) -> None:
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
                                data_type="TEXT",
                                is_nullable=False,
                            ),
                            DatabaseColumnMetadata(
                                name="revenue",
                                data_type="NUMERIC",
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
        lambda *_args, **kwargs: ReadOnlyQueryExecutionResult(
            columns=["country", "revenue"],
            rows=[{"country": "TR", "revenue": 120}],
            row_count=1,
            duration_ms=7,
            row_limit=int(kwargs.get("row_limit", 20)),
            timeout_seconds=int(kwargs.get("timeout_seconds", 10)),
            timeout_enforced=False,
        ),
    )


def _answered_pipeline_result() -> QueryPipelineSkeletonResult:
    return QueryPipelineSkeletonResult(
        assistant_content="TR has 120 revenue.",
        metadata={
            "query_pipeline_status": "answered",
            "sql_generation": {
                "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                "sql_hash": "sql-hash-123",
                "confidence": 0.9,
                "explanation": "Aggregate revenue by country.",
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


def _clarification_pipeline_result() -> QueryPipelineSkeletonResult:
    return QueryPipelineSkeletonResult(
        assistant_content="Which country?",
        metadata={
            "query_pipeline_status": "needs_clarification",
            "clarification": {"question": "Which country?", "reason": "ambiguous"},
        },
    )


def _all_signals(session: Session) -> list[ProductSignal]:
    return list(session.execute(select(ProductSignal)).scalars().all())


# ---------------------------------------------------------------------------
# rerun-sql — sql_edit_pair
# ---------------------------------------------------------------------------


def test_rerun_success_records_sql_edit_pair(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = _register(client, "ada@example.com")
    workspace_id, chat_session_id, llm_id, db_id = _bootstrap_workspace(client, token)
    _stub_pipeline(monkeypatch, _answered_pipeline_result())
    ask_response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}/ask",
        json={
            "question": "Show revenue by country",
            "llm_provider_connection_id": llm_id,
            "database_connection_id": db_id,
        },
        headers=_auth(token),
    )
    assert ask_response.status_code == 201, ask_response.text
    assistant_message_id = ask_response.json()["assistant_message"]["id"]

    _stub_rerun_execution(monkeypatch)
    rerun_response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}"
        f"/messages/{assistant_message_id}/rerun-sql",
        json={"sql": "SELECT country, revenue FROM orders"},
        headers=_auth(token),
    )
    assert rerun_response.status_code == 201, rerun_response.text

    signals = [
        s
        for s in _all_signals(session)
        if s.signal_type is ProductSignalType.SQL_EDIT_PAIR
    ]
    assert len(signals) == 1
    payload = signals[0].payload_json
    assert payload["execution_status"] == "succeeded"
    assert payload["validation_passed"] is True
    assert payload["source_sql_hash"] == "sql-hash-123"
    assert payload["source_message_id"] == assistant_message_id


def test_rerun_validation_failure_records_sql_edit_pair(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = _register(client, "ada@example.com")
    workspace_id, chat_session_id, llm_id, db_id = _bootstrap_workspace(client, token)
    _stub_pipeline(monkeypatch, _answered_pipeline_result())
    ask_response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}/ask",
        json={
            "question": "Show revenue by country",
            "llm_provider_connection_id": llm_id,
            "database_connection_id": db_id,
        },
        headers=_auth(token),
    )
    assistant_message_id = ask_response.json()["assistant_message"]["id"]

    rerun_response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}"
        f"/messages/{assistant_message_id}/rerun-sql",
        json={"sql": "DELETE FROM orders"},
        headers=_auth(token),
    )
    assert rerun_response.status_code == 400
    signals = [
        s
        for s in _all_signals(session)
        if s.signal_type is ProductSignalType.SQL_EDIT_PAIR
    ]
    assert len(signals) == 1
    assert signals[0].payload_json["validation_passed"] is False
    assert signals[0].payload_json["execution_status"] == "not_started"


# ---------------------------------------------------------------------------
# ask — clarification_outcome
# ---------------------------------------------------------------------------


def test_ask_after_clarification_records_clarification_outcome(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = _register(client, "ada@example.com")
    workspace_id, chat_session_id, llm_id, db_id = _bootstrap_workspace(client, token)

    # First turn: pipeline returns a clarification question.
    _stub_pipeline(monkeypatch, _clarification_pipeline_result())
    first = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}/ask",
        json={
            "question": "Show revenue",
            "llm_provider_connection_id": llm_id,
            "database_connection_id": db_id,
        },
        headers=_auth(token),
    )
    assert first.status_code == 201
    assert first.json()["assistant_message"]["metadata"][
        "query_pipeline_status"
    ] == "needs_clarification"

    # Second turn: the answer is now available; the ask endpoint should record
    # a clarification_outcome tying the two together.
    _stub_pipeline(monkeypatch, _answered_pipeline_result())
    second = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}/ask",
        json={
            "question": "Turkey",
            "llm_provider_connection_id": llm_id,
            "database_connection_id": db_id,
        },
        headers=_auth(token),
    )
    assert second.status_code == 201

    signals = [
        s
        for s in _all_signals(session)
        if s.signal_type is ProductSignalType.CLARIFICATION_OUTCOME
    ]
    assert len(signals) == 1
    assert signals[0].payload_json["resulting_status"] == "answered"


def test_ask_records_no_clarification_outcome_when_no_prior_clarification(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = _register(client, "ada@example.com")
    workspace_id, chat_session_id, llm_id, db_id = _bootstrap_workspace(client, token)
    _stub_pipeline(monkeypatch, _answered_pipeline_result())
    response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}/ask",
        json={
            "question": "Show revenue",
            "llm_provider_connection_id": llm_id,
            "database_connection_id": db_id,
        },
        headers=_auth(token),
    )
    assert response.status_code == 201
    assert (
        session.query(ProductSignal)
        .filter_by(signal_type=ProductSignalType.CLARIFICATION_OUTCOME)
        .count()
        == 0
    )


# ---------------------------------------------------------------------------
# policy_denial capture from the ask route
# ---------------------------------------------------------------------------


def _policy_denied_pipeline_result() -> QueryPipelineSkeletonResult:
    return QueryPipelineSkeletonResult(
        assistant_content="This query was blocked.",
        metadata={
            "query_pipeline_status": "policy_denied",
            "sql_generation": {
                "sql": "SELECT * FROM restricted",
                "sql_hash": "denied-hash",
                "confidence": 0.5,
                "explanation": "Would read a restricted table.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "not_started",
            "data_access_policy": {
                "status": "denied",
                "violations": ["Access to table 'restricted' is denied by policy."],
                "rule_count": 2,
            },
        },
    )


def test_ask_does_not_forge_policy_denial_signal(
    client: TestClient, session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Signal capture stays in ``_policy_denied_result`` — the ask route relies on
    the pipeline having already recorded the signal. This test asserts the ask
    route does not double-record the same denial when the pipeline stub omits it.
    """

    token = _register(client, "ada@example.com")
    workspace_id, chat_session_id, llm_id, db_id = _bootstrap_workspace(client, token)
    _stub_pipeline(monkeypatch, _policy_denied_pipeline_result())
    response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session_id}/ask",
        json={
            "question": "Show restricted data",
            "llm_provider_connection_id": llm_id,
            "database_connection_id": db_id,
        },
        headers=_auth(token),
    )
    assert response.status_code == 201
    # No policy_denial signal from the ask route itself; the stub pipeline did
    # not run the pipeline's own recorder path.
    assert (
        session.query(ProductSignal)
        .filter_by(signal_type=ProductSignalType.POLICY_DENIAL)
        .count()
        == 0
    )
    # Also ensure the assistant message reflects the policy denial to prove the
    # route is otherwise wired correctly for this pipeline shape.
    denied_message = (
        session.query(ChatMessage)
        .filter_by(role="assistant")
        .order_by(ChatMessage.created_at.desc())
        .first()
    )
    assert denied_message is not None
    assert denied_message.metadata_json["query_pipeline_status"] == "policy_denied"
