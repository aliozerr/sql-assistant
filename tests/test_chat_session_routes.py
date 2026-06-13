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
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        email_from_address=None,
        smtp_host=None,
        smtp_username=None,
        smtp_password=None,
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


def test_create_chat_session_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000/sessions",
        json={"title": "Revenue analysis"},
    )

    assert response.status_code == 401


def test_create_chat_session_returns_workspace_scoped_session(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions",
        json={"title": " Revenue   analysis "},
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    assert response.json()["workspace_id"] == workspace["id"]
    assert response.json()["title"] == "Revenue analysis"
    assert response.json()["created_at"]
    assert response.json()["updated_at"]
    audit_log = session.query(AuditLog).filter_by(event_type="chat_session.created").one()
    assert audit_log.metadata_json == {"chat_session_id": response.json()["id"]}


def test_create_chat_session_rejects_workspace_non_member(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/sessions",
        json={"title": "Revenue analysis"},
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404


def test_create_chat_session_returns_404_for_missing_workspace(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")

    response = client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000/sessions",
        json={"title": "Revenue analysis"},
        headers=auth_headers(token),
    )

    assert response.status_code == 404


def test_list_chat_sessions_returns_current_user_workspace_sessions(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")
    other_workspace = create_workspace(client, second_token, "Grace Analytics")
    create_chat_session(client, first_token, workspace["id"], "First")
    create_chat_session(client, first_token, workspace["id"], "Second")
    create_chat_session(client, second_token, other_workspace["id"], "Other")

    response = client.get(
        f"/workspaces/{workspace['id']}/sessions",
        headers=auth_headers(first_token),
    )

    assert response.status_code == 200
    assert [chat_session["title"] for chat_session in response.json()] == ["Second", "First"]


def test_get_chat_session_returns_owned_workspace_session(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")

    response = client.get(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["id"] == chat_session["id"]
    assert response.json()["title"] == "Revenue"


def test_get_chat_session_returns_404_for_other_users_session(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    first_workspace = create_workspace(client, first_token, "Ada Analytics")
    second_workspace = create_workspace(client, second_token, "Grace Analytics")
    other_chat_session = create_chat_session(client, second_token, second_workspace["id"], "Other")

    response = client.get(
        f"/workspaces/{first_workspace['id']}/sessions/{other_chat_session['id']}",
        headers=auth_headers(first_token),
    )

    assert response.status_code == 404


def test_delete_chat_session_removes_owned_session_and_logs_audit(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    chat_session = create_chat_session(client, token, workspace["id"], "Revenue")

    response = client.delete(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}",
        headers=auth_headers(token),
    )
    list_response = client.get(
        f"/workspaces/{workspace['id']}/sessions",
        headers=auth_headers(token),
    )

    assert response.status_code == 204
    assert list_response.json() == []
    audit_log = session.query(AuditLog).filter_by(event_type="chat_session.deleted").one()
    assert audit_log.metadata_json == {"chat_session_id": chat_session["id"]}


def test_delete_chat_session_returns_404_for_missing_session(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.delete(
        f"/workspaces/{workspace['id']}/sessions/00000000-0000-0000-0000-000000000000",
        headers=auth_headers(token),
    )

    assert response.status_code == 404
