from __future__ import annotations

from collections.abc import Generator
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import UsageEventStatus, UsageOperationType
from sql_assistant.platform.observability.usage_event_service import create_usage_event
from sql_assistant.platform.workspace.service import get_workspace_by_id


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
    """Create a workspace through the API and return the response body."""

    response = client.post(
        "/workspaces",
        json={"name": name},
        headers=auth_headers(token),
    )
    return dict(response.json())


def test_get_workspace_metrics_summary_requires_authentication(client: TestClient) -> None:
    response = client.get("/workspaces/00000000-0000-0000-0000-000000000000/metrics/summary")

    assert response.status_code == 401


def test_get_workspace_metrics_summary_returns_secretless_aggregates(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace_body = create_workspace(client, token, "Ada Analytics")
    workspace = get_workspace_by_id(session, UUID(workspace_body["id"]))
    assert workspace is not None
    create_usage_event(
        session,
        workspace=workspace,
        model="llama-3.3-70b",
        operation_type=UsageOperationType.SQL_GENERATION,
        input_tokens=100,
        output_tokens=25,
        total_tokens=125,
        duration_ms=100,
        status=UsageEventStatus.SUCCEEDED,
        metadata={"provider_type": "groq", "api_key": "must-not-leak"},
    )
    session.flush()

    response = client.get(
        f"/workspaces/{workspace_body['id']}/metrics/summary",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["workspace_id"] == workspace_body["id"]
    assert body["totals"]["event_count"] == 1
    assert body["totals"]["success_rate"] == 1.0
    assert body["totals"]["total_tokens"] == 125
    assert body["operation_counts"] == [{"name": "sql_generation", "count": 1}]
    assert body["model_summaries"] == [
        {
            "provider_type": "groq",
            "model": "llama-3.3-70b",
            "event_count": 1,
            "average_duration_ms": 100.0,
            "p50_duration_ms": 100.0,
            "p95_duration_ms": 100.0,
            "total_tokens": 125,
        }
    ]
    assert "api_key" not in str(body)
    assert "must-not-leak" not in str(body)


def test_get_workspace_metrics_summary_rejects_workspace_non_member(
    client: TestClient,
) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")

    response = client.get(
        f"/workspaces/{workspace['id']}/metrics/summary",
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404


def test_reset_workspace_metrics_clears_usage_and_records_maintenance_run(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace_body = create_workspace(client, token, "Ada Analytics")
    workspace = get_workspace_by_id(session, UUID(workspace_body["id"]))
    assert workspace is not None
    create_usage_event(
        session,
        workspace=workspace,
        model="llama-3.3-70b",
        operation_type=UsageOperationType.SQL_GENERATION,
        total_tokens=125,
        duration_ms=100,
        status=UsageEventStatus.SUCCEEDED,
    )
    session.commit()

    reset_response = client.post(
        f"/workspaces/{workspace_body['id']}/metrics/reset",
        headers=auth_headers(token),
    )

    assert reset_response.status_code == 200, reset_response.text
    assert reset_response.json() == {
        "workspace_id": workspace_body["id"],
        "deleted_event_count": 1,
    }

    summary_response = client.get(
        f"/workspaces/{workspace_body['id']}/metrics/summary",
        headers=auth_headers(token),
    )
    assert summary_response.json()["totals"]["event_count"] == 0

    operations_response = client.get(
        f"/workspaces/{workspace_body['id']}/operations/status",
        headers=auth_headers(token),
    )
    maintenance_runs = operations_response.json()["maintenance_runs"]
    assert any(
        run["task_name"] == "reset_usage_metrics"
        and run["status"] == "succeeded"
        and run["summary"]["deleted_event_count"] == 1
        for run in maintenance_runs
    )


def test_reset_workspace_metrics_rejects_workspace_non_member(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/metrics/reset",
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404
