from __future__ import annotations

from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import AuditLog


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


def register_and_get_token(client: TestClient, email: str = "ada@example.com") -> str:
    """Register a user and return its access token."""

    response = client.post(
        "/auth/register",
        json={"email": email, "password": "Correct-password1!"},
    )
    return str(response.json()["access_token"])


def auth_headers(token: str) -> dict[str, str]:
    """Return authorization headers for a bearer token."""

    return {"Authorization": f"Bearer {token}"}


def test_create_workspace_requires_authentication(client: TestClient) -> None:
    response = client.post("/workspaces", json={"name": "Ada Analytics"})

    assert response.status_code == 401


def test_create_workspace_returns_owner_workspace(client: TestClient, session: Session) -> None:
    token = register_and_get_token(client)

    response = client.post(
        "/workspaces",
        json={"name": " Ada Analytics Team "},
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    assert response.json()["name"] == "Ada Analytics Team"
    assert response.json()["slug"] == "ada-analytics-team"
    assert response.json()["role"] == "owner"
    audit_log = session.query(AuditLog).filter_by(event_type="workspace.created").one()
    assert audit_log.metadata_json == {"slug": "ada-analytics-team"}


def test_create_workspace_rejects_duplicate_slug(client: TestClient) -> None:
    token = register_and_get_token(client)
    headers = auth_headers(token)
    first_response = client.post("/workspaces", json={"name": "Ada Analytics"}, headers=headers)
    duplicate_response = client.post(
        "/workspaces",
        json={"name": " ADA analytics! "},
        headers=headers,
    )

    assert first_response.status_code == 201
    assert duplicate_response.status_code == 409


def test_list_workspaces_returns_current_user_workspaces_only(client: TestClient) -> None:
    first_token = register_and_get_token(client, email="ada@example.com")
    second_token = register_and_get_token(client, email="grace@example.com")

    client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(first_token),
    )
    client.post(
        "/workspaces",
        json={"name": "Ada Reporting"},
        headers=auth_headers(first_token),
    )
    client.post(
        "/workspaces",
        json={"name": "Grace Analytics"},
        headers=auth_headers(second_token),
    )

    response = client.get("/workspaces", headers=auth_headers(first_token))

    assert response.status_code == 200
    assert [workspace["slug"] for workspace in response.json()] == [
        "ada-analytics",
        "ada-reporting",
    ]
    assert [workspace["role"] for workspace in response.json()] == ["owner", "owner"]
