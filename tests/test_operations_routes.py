from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta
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
from sql_assistant.platform.models import MaintenanceRunStatus
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_maintenance_run,
)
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


def test_get_workspace_operational_status_returns_secretless_runs(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "owner@example.com")
    workspace_body = create_workspace(client, token, "Ops Analytics")
    workspace = get_workspace_by_id(session, UUID(workspace_body["id"]))
    assert workspace is not None
    started_at = datetime(2026, 6, 9, 10, 0, tzinfo=UTC)
    maintenance_run = create_maintenance_run(
        session,
        task_name="query_memory_embedding_backfill",
        workspace=workspace,
        metadata={"api_key": "must-not-leak"},
        now=started_at,
    )
    complete_maintenance_run(
        session,
        maintenance_run,
        status=MaintenanceRunStatus.SUCCEEDED,
        summary={"attempted": 1, "embedded": 1},
        now=started_at + timedelta(seconds=5),
    )
    session.commit()

    response = client.get(
        f"/workspaces/{workspace_body['id']}/operations/status",
        headers=auth_headers(token),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body == {
        "workspace_id": workspace_body["id"],
        "maintenance_runs": [
            {
                "id": str(maintenance_run.id),
                "task_name": "query_memory_embedding_backfill",
                "status": "succeeded",
                "started_at": started_at.replace(tzinfo=None).isoformat(),
                "completed_at": (started_at + timedelta(seconds=5))
                .replace(tzinfo=None)
                .isoformat(),
                "summary": {"attempted": 1, "embedded": 1},
                "error_code": None,
            }
        ],
    }
    assert "must-not-leak" not in str(body)


def test_get_workspace_operational_status_rejects_workspace_non_member(
    client: TestClient,
) -> None:
    owner_token = register_and_get_token(client, "owner@example.com")
    outsider_token = register_and_get_token(client, "outsider@example.com")
    workspace = create_workspace(client, owner_token, "Ops Analytics")

    response = client.get(
        f"/workspaces/{workspace['id']}/operations/status",
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404


def register_and_get_token(client: TestClient, email: str) -> str:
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
    return {"Authorization": f"Bearer {token}"}


def create_workspace(client: TestClient, token: str, name: str) -> dict[str, str]:
    response = client.post(
        "/workspaces",
        json={"name": name},
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())
