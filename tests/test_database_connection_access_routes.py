from __future__ import annotations

from collections.abc import Generator
from typing import Any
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
from sql_assistant.platform.models import (
    AuditLog,
    DatabaseConnectionMemberAccess,
    User,
    WorkspaceMember,
    WorkspaceRole,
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
def settings() -> Settings:
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        fernet_key="test-fernet-key",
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


def add_workspace_member(
    session: Session,
    *,
    workspace_id: str,
    user_email: str,
    role: WorkspaceRole = WorkspaceRole.MEMBER,
) -> str:
    """Add an existing test user to a workspace and return its user id."""

    user = session.query(User).filter_by(email=user_email).one()
    session.add(
        WorkspaceMember(
            workspace_id=UUID(workspace_id),
            user_id=user.id,
            role=role,
        ),
    )
    session.commit()
    return str(user.id)


def create_workspace_with_connection(
    client: TestClient,
    owner_token: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create a workspace and a sqlite database connection owned by the token user."""

    workspace = client.post(
        "/workspaces",
        json={"name": "Access Analytics"},
        headers=auth_headers(owner_token),
    ).json()
    connection = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={"name": "Warehouse", "provider_type": "sqlite", "database_name": ":memory:"},
        headers=auth_headers(owner_token),
    ).json()
    return workspace, connection


def access_url(workspace_id: str, connection_id: str) -> str:
    """Build the access management endpoint URL for a connection."""

    return f"/workspaces/{workspace_id}/database-connections/{connection_id}/access"


def restrict_connection(
    client: TestClient,
    owner_token: str,
    workspace_id: str,
    connection_id: str,
) -> None:
    """Mark a connection as access restricted through the API."""

    response = client.put(
        access_url(workspace_id, connection_id),
        json={"access_restricted": True},
        headers=auth_headers(owner_token),
    )
    assert response.status_code == 200, response.text


def stub_answered_pipeline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the SQL pipeline with a canned answered result."""

    def fake_run_sql_pipeline_skeleton(**_kwargs: object) -> QueryPipelineSkeletonResult:
        return QueryPipelineSkeletonResult(
            assistant_content="There is one row.",
            metadata={
                "query_pipeline_status": "answered",
                "sql_generation": {
                    "sql": "SELECT 1 AS n",
                    "sql_hash": "sql-hash-1",
                    "confidence": 0.9,
                    "explanation": "Selects one.",
                },
                "sql_validation": {"is_valid": True, "errors": []},
                "sql_execution_status": "succeeded",
                "sql_execution": {
                    "columns": ["n"],
                    "rows": [{"n": 1}],
                    "row_count": 1,
                    "row_limit": 20,
                    "duration_ms": 3,
                    "timeout_seconds": 10,
                    "timeout_enforced": False,
                },
            },
        )

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        fake_run_sql_pipeline_skeleton,
    )


def create_llm_connection(client: TestClient, owner_token: str, workspace_id: str) -> str:
    """Create an LLM provider connection and return its id."""

    response = client.post(
        f"/workspaces/{workspace_id}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(owner_token),
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def ask_question(
    client: TestClient,
    token: str,
    workspace_id: str,
    llm_connection_id: str,
    database_connection_id: str,
) -> tuple[int, dict[str, Any]]:
    """Create a chat session for the token user and ask one question."""

    chat_session = client.post(
        f"/workspaces/{workspace_id}/sessions",
        json={"title": "Numbers"},
        headers=auth_headers(token),
    ).json()
    response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session['id']}/ask",
        json={
            "question": "How many rows?",
            "llm_provider_connection_id": llm_connection_id,
            "database_connection_id": database_connection_id,
        },
        headers=auth_headers(token),
    )
    body = dict(response.json()) if response.content else {}
    return response.status_code, body


def test_connection_response_reports_unrestricted_by_default(client: TestClient) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    _, connection = create_workspace_with_connection(client, owner_token)

    assert connection["access_restricted"] is False


def test_unrestricted_connection_stays_visible_to_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(member_token),
    )

    assert response.status_code == 200
    assert [item["id"] for item in response.json()] == [connection["id"]]


def test_unrestricted_connection_ignores_inert_grant_rows(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    register_and_get_token(client, "grace@example.com")
    other_member_token = register_and_get_token(client, "linus@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    granted_user_id = add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )
    add_workspace_member(session, workspace_id=workspace["id"], user_email="linus@example.com")

    grant_response = client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": granted_user_id},
        headers=auth_headers(owner_token),
    )
    list_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(other_member_token),
    )

    assert grant_response.status_code == 201
    # Without the restriction marker, grant rows change nothing for anyone.
    assert [item["id"] for item in list_response.json()] == [connection["id"]]


def test_restricted_connection_hidden_from_non_granted_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    member_list = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(member_token),
    )
    owner_list = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(owner_token),
    )

    assert member_list.status_code == 200
    assert member_list.json() == []
    assert [item["id"] for item in owner_list.json()] == [connection["id"]]
    assert owner_list.json()[0]["access_restricted"] is True


def test_restricted_connection_visible_to_granted_member_and_admin(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    admin_token = register_and_get_token(client, "hopper@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    member_user_id = add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )
    add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="hopper@example.com",
        role=WorkspaceRole.ADMIN,
    )

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    grant_response = client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": member_user_id},
        headers=auth_headers(owner_token),
    )
    member_list = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(member_token),
    )
    admin_list = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(admin_token),
    )

    assert grant_response.status_code == 201
    assert [item["id"] for item in member_list.json()] == [connection["id"]]
    # Members still get the reduced selector shape, never admin fields.
    assert set(member_list.json()[0]) == {"id", "name", "provider_type", "is_active"}
    assert [item["id"] for item in admin_list.json()] == [connection["id"]]


def test_access_management_requires_workspace_admin(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    member_user_id = add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )

    get_response = client.get(
        access_url(workspace["id"], connection["id"]),
        headers=auth_headers(member_token),
    )
    put_response = client.put(
        access_url(workspace["id"], connection["id"]),
        json={"access_restricted": True},
        headers=auth_headers(member_token),
    )
    grant_response = client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": member_user_id},
        headers=auth_headers(member_token),
    )
    revoke_response = client.delete(
        f"{access_url(workspace['id'], connection['id'])}/grants/{member_user_id}",
        headers=auth_headers(member_token),
    )

    assert get_response.status_code == 403
    assert put_response.status_code == 403
    assert grant_response.status_code == 403
    assert revoke_response.status_code == 403


def test_access_management_returns_404_for_non_member(client: TestClient) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    outsider_token = register_and_get_token(client, "mallory@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    response = client.get(
        access_url(workspace["id"], connection["id"]),
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404


def test_access_toggle_and_grants_write_audit_logs(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    member_user_id = add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": member_user_id},
        headers=auth_headers(owner_token),
    )
    client.delete(
        f"{access_url(workspace['id'], connection['id'])}/grants/{member_user_id}",
        headers=auth_headers(owner_token),
    )
    unrestrict_response = client.put(
        access_url(workspace["id"], connection["id"]),
        json={"access_restricted": False},
        headers=auth_headers(owner_token),
    )

    assert unrestrict_response.status_code == 200
    restricted_log = (
        session.query(AuditLog)
        .filter_by(event_type="database_connection.access_restricted")
        .one()
    )
    assert restricted_log.metadata_json == {"database_connection_id": connection["id"]}
    granted_log = (
        session.query(AuditLog).filter_by(event_type="database_connection.access_granted").one()
    )
    assert granted_log.metadata_json == {
        "database_connection_id": connection["id"],
        "member_user_id": member_user_id,
    }
    revoked_log = (
        session.query(AuditLog).filter_by(event_type="database_connection.access_revoked").one()
    )
    assert revoked_log.metadata_json == {
        "database_connection_id": connection["id"],
        "member_user_id": member_user_id,
    }
    session.query(AuditLog).filter_by(
        event_type="database_connection.access_unrestricted"
    ).one()


def test_access_toggle_without_change_skips_audit_log(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    response = client.put(
        access_url(workspace["id"], connection["id"]),
        json={"access_restricted": False},
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 200
    assert (
        session.query(AuditLog)
        .filter_by(event_type="database_connection.access_unrestricted")
        .count()
        == 0
    )


def test_grant_is_idempotent_and_listed(client: TestClient, session: Session) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    member_user_id = add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )

    first = client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": member_user_id},
        headers=auth_headers(owner_token),
    )
    second = client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": member_user_id},
        headers=auth_headers(owner_token),
    )
    access = client.get(
        access_url(workspace["id"], connection["id"]),
        headers=auth_headers(owner_token),
    )

    assert first.status_code == 201
    assert second.status_code == 201
    assert session.query(DatabaseConnectionMemberAccess).count() == 1
    grants = access.json()["grants"]
    assert [grant["user_id"] for grant in grants] == [member_user_id]
    assert grants[0]["email"] == "grace@example.com"


def test_grant_rejects_non_workspace_member(client: TestClient, session: Session) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    register_and_get_token(client, "mallory@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    outsider = session.query(User).filter_by(email="mallory@example.com").one()

    response = client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": str(outsider.id)},
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 404
    assert session.query(DatabaseConnectionMemberAccess).count() == 0


def test_revoke_missing_grant_returns_404(client: TestClient, session: Session) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    member_user_id = add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )

    response = client.delete(
        f"{access_url(workspace['id'], connection['id'])}/grants/{member_user_id}",
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 404


def test_ask_returns_404_for_non_granted_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    llm_connection_id = create_llm_connection(client, owner_token, workspace["id"])
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    status_code, body = ask_question(
        client,
        member_token,
        workspace["id"],
        llm_connection_id,
        connection["id"],
    )

    assert status_code == 404
    assert body["detail"] == "Database connection was not found."


def test_ask_succeeds_for_granted_member(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    llm_connection_id = create_llm_connection(client, owner_token, workspace["id"])
    member_user_id = add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )
    stub_answered_pipeline(monkeypatch)

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    grant_response = client.post(
        f"{access_url(workspace['id'], connection['id'])}/grants",
        json={"user_id": member_user_id},
        headers=auth_headers(owner_token),
    )
    status_code, body = ask_question(
        client,
        member_token,
        workspace["id"],
        llm_connection_id,
        connection["id"],
    )

    assert grant_response.status_code == 201
    assert status_code == 201, body
    assert body["assistant_message"]["content"] == "There is one row."


def test_ask_succeeds_for_owner_on_restricted_connection(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    llm_connection_id = create_llm_connection(client, owner_token, workspace["id"])
    stub_answered_pipeline(monkeypatch)

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    status_code, body = ask_question(
        client,
        owner_token,
        workspace["id"],
        llm_connection_id,
        connection["id"],
    )

    assert status_code == 201, body


def test_rerun_returns_404_after_member_loses_access(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    llm_connection_id = create_llm_connection(client, owner_token, workspace["id"])
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")
    stub_answered_pipeline(monkeypatch)

    chat_session = client.post(
        f"/workspaces/{workspace['id']}/sessions",
        json={"title": "Numbers"},
        headers=auth_headers(member_token),
    ).json()
    ask_response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}/ask",
        json={
            "question": "How many rows?",
            "llm_provider_connection_id": llm_connection_id,
            "database_connection_id": connection["id"],
        },
        headers=auth_headers(member_token),
    )
    assert ask_response.status_code == 201, ask_response.text
    assistant_message_id = ask_response.json()["assistant_message"]["id"]

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    rerun_response = client.post(
        f"/workspaces/{workspace['id']}/sessions/{chat_session['id']}"
        f"/messages/{assistant_message_id}/rerun-sql",
        json={"sql": "SELECT 2 AS n"},
        headers=auth_headers(member_token),
    )

    assert rerun_response.status_code == 404
    assert rerun_response.json()["detail"] == "Database connection was not found."


def test_saved_reports_hidden_and_unrunnable_for_non_granted_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")
    report = client.post(
        f"/workspaces/{workspace['id']}/saved-reports",
        json={
            "name": "Ones",
            "question": "What is one?",
            "database_connection_id": connection["id"],
            "generated_sql": "SELECT 1 AS n",
            "sql_hash": "abc",
            "visualization": None,
        },
        headers=auth_headers(owner_token),
    ).json()

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    member_listing = client.get(
        f"/workspaces/{workspace['id']}/saved-reports",
        headers=auth_headers(member_token),
    )
    member_run = client.post(
        f"/workspaces/{workspace['id']}/saved-reports/{report['id']}/run",
        headers=auth_headers(member_token),
    )
    member_delete = client.delete(
        f"/workspaces/{workspace['id']}/saved-reports/{report['id']}",
        headers=auth_headers(member_token),
    )
    member_create = client.post(
        f"/workspaces/{workspace['id']}/saved-reports",
        json={
            "name": "Twos",
            "question": "What is two?",
            "database_connection_id": connection["id"],
            "generated_sql": "SELECT 2 AS n",
            "sql_hash": "def",
            "visualization": None,
        },
        headers=auth_headers(member_token),
    )
    owner_listing = client.get(
        f"/workspaces/{workspace['id']}/saved-reports",
        headers=auth_headers(owner_token),
    )
    owner_run = client.post(
        f"/workspaces/{workspace['id']}/saved-reports/{report['id']}/run",
        headers=auth_headers(owner_token),
    )

    assert member_listing.status_code == 200
    assert member_listing.json() == []
    assert member_run.status_code == 404
    assert member_delete.status_code == 404
    assert member_create.status_code == 404
    assert [item["id"] for item in owner_listing.json()] == [report["id"]]
    assert owner_run.status_code == 200


def test_report_schedules_hidden_and_uncreatable_for_non_granted_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")
    report = client.post(
        f"/workspaces/{workspace['id']}/saved-reports",
        json={
            "name": "Ones",
            "question": "What is one?",
            "database_connection_id": connection["id"],
            "generated_sql": "SELECT 1 AS n",
            "sql_hash": "abc",
            "visualization": None,
        },
        headers=auth_headers(owner_token),
    ).json()
    schedule = client.post(
        f"/workspaces/{workspace['id']}/report-schedules",
        json={
            "saved_report_id": report["id"],
            "frequency": "daily",
            "hour_utc": 8,
            "minute_utc": 0,
            "day_of_week": None,
            "day_of_month": None,
            "recipients": ["team@example.com"],
        },
        headers=auth_headers(owner_token),
    ).json()

    restrict_connection(client, owner_token, workspace["id"], connection["id"])
    member_listing = client.get(
        f"/workspaces/{workspace['id']}/report-schedules",
        headers=auth_headers(member_token),
    )
    member_create = client.post(
        f"/workspaces/{workspace['id']}/report-schedules",
        json={
            "saved_report_id": report["id"],
            "frequency": "daily",
            "hour_utc": 9,
            "minute_utc": 0,
            "day_of_week": None,
            "day_of_month": None,
            "recipients": ["grace@example.com"],
        },
        headers=auth_headers(member_token),
    )
    member_update = client.patch(
        f"/workspaces/{workspace['id']}/report-schedules/{schedule['id']}",
        json={"is_active": False},
        headers=auth_headers(member_token),
    )
    member_delete = client.delete(
        f"/workspaces/{workspace['id']}/report-schedules/{schedule['id']}",
        headers=auth_headers(member_token),
    )
    owner_listing = client.get(
        f"/workspaces/{workspace['id']}/report-schedules",
        headers=auth_headers(owner_token),
    )

    assert member_listing.status_code == 200
    assert member_listing.json() == []
    assert member_create.status_code == 404
    assert member_update.status_code == 404
    assert member_delete.status_code == 404
    assert [item["id"] for item in owner_listing.json()] == [schedule["id"]]
