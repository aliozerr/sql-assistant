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
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.models import Workspace
from sql_assistant.platform.service import get_workspace_by_id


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
    return Settings(jwt_secret_key="test-secret-with-at-least-32-bytes")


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
    """Register a user and return its access token."""

    response = client.post(
        "/auth/register",
        json={"email": email, "password": "correct-password"},
    )
    return str(response.json()["access_token"])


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


def get_workspace(session: Session, workspace_id: str) -> Workspace:
    """Return a persisted workspace by id for test setup."""

    workspace = get_workspace_by_id(session, UUID(workspace_id))
    assert workspace is not None
    return workspace


def test_list_workspace_audit_logs_requires_authentication(client: TestClient) -> None:
    response = client.get("/workspaces/00000000-0000-0000-0000-000000000000/audit-logs")

    assert response.status_code == 401


def test_list_workspace_audit_logs_returns_workspace_events(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace_body = create_workspace(client, token, "Ada Analytics")
    workspace = get_workspace(session, workspace_body["id"])
    create_audit_log(
        session,
        event_type="database_connection.created",
        workspace=workspace,
        metadata={"database_connection_id": "db-1"},
    )
    session.commit()

    response = client.get(
        f"/workspaces/{workspace_body['id']}/audit-logs",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    events = response.json()
    assert [event["event_type"] for event in events] == [
        "workspace.created",
        "database_connection.created",
    ]
    assert events[1]["metadata"] == {"database_connection_id": "db-1"}


def test_list_workspace_audit_logs_rejects_workspace_non_member(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")

    response = client.get(
        f"/workspaces/{workspace['id']}/audit-logs",
        headers=auth_headers(second_token),
    )

    assert response.status_code == 403
