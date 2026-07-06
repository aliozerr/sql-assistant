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
from sql_assistant.platform.models import AuditLog
from sql_assistant.platform.observability.audit_service import create_audit_log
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


def test_list_workspace_audit_logs_requires_authentication(client: TestClient) -> None:
    response = client.get("/workspaces/00000000-0000-0000-0000-000000000000/audit-logs")

    assert response.status_code == 401


def test_list_workspace_audit_logs_returns_secretless_workspace_events(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace_body = create_workspace(client, token, "Ada Analytics")
    connection_response = client.post(
        f"/workspaces/{workspace_body['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
            "password": "db-secret",
        },
        headers=auth_headers(token),
    )
    assert connection_response.status_code == 201

    response = client.get(
        f"/workspaces/{workspace_body['id']}/audit-logs",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    events = response.json()
    workspace_events = [event for event in events if event["workspace_id"] is not None]
    assert [event["event_type"] for event in workspace_events] == [
        "database_connection.created",
        "workspace.created",
    ]
    # The viewer's own account-level auth events are surfaced alongside them.
    account_event_types = {event["event_type"] for event in events if event["workspace_id"] is None}
    assert "auth.registered" in account_event_types

    connection_event = workspace_events[0]
    assert connection_event["metadata"] == {
        "database_connection_id": connection_response.json()["id"],
        "provider_type": "postgresql",
    }
    assert "password" not in connection_event["metadata"]
    assert "encrypted_password" not in connection_event["metadata"]


def test_list_workspace_audit_logs_rejects_workspace_non_member(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")

    response = client.get(
        f"/workspaces/{workspace['id']}/audit-logs",
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404


def test_list_workspace_audit_logs_does_not_prune_expired_logs_on_read(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace_body = create_workspace(client, token, "Ada Analytics")
    workspace = get_workspace_by_id(session, UUID(workspace_body["id"]))
    assert workspace is not None
    old_log = create_audit_log(session, event_type="old.event", workspace=workspace)
    old_log.created_at = datetime.now(UTC) - timedelta(days=181)
    session.commit()

    response = client.get(
        f"/workspaces/{workspace_body['id']}/audit-logs",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    workspace_event_types = [
        event["event_type"] for event in response.json() if event["workspace_id"] is not None
    ]
    assert workspace_event_types == [
        "workspace.created",
        "old.event",
    ]
    assert session.query(AuditLog).filter_by(event_type="old.event").one_or_none() is not None


def test_list_workspace_audit_logs_surfaces_only_the_viewer_own_auth_events(
    client: TestClient,
) -> None:
    viewer_token = register_and_get_token(client, "ada@example.com")
    # A second user's account-level auth events must not leak into the view.
    register_and_get_token(client, "grace@example.com")
    workspace_body = create_workspace(client, viewer_token, "Ada Analytics")

    response = client.get(
        f"/workspaces/{workspace_body['id']}/audit-logs",
        headers=auth_headers(viewer_token),
    )

    assert response.status_code == 200
    account_events = [event for event in response.json() if event["workspace_id"] is None]
    assert {event["event_type"] for event in account_events} == {
        "auth.registered",
        "auth.email_verification_code_created",
        "auth.email_verified",
    }
    # Exactly the viewer's three account events — none of the other user's leak in.
    assert len(account_events) == 3
