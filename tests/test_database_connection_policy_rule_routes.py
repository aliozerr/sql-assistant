from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.llm.providers import LLMChatRequest, LLMChatResult
from sql_assistant.platform.models import (
    AuditLog,
    DataAccessPolicyRule,
    LLMProviderConnection,
    User,
    WorkspaceMember,
    WorkspaceRole,
)
from sql_assistant.platform.query.query_pipeline_service import run_sql_pipeline_skeleton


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
    *,
    database_name: str = ":memory:",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Create a workspace and a sqlite database connection owned by the token user."""

    workspace = client.post(
        "/workspaces",
        json={"name": "Policy Analytics"},
        headers=auth_headers(owner_token),
    ).json()
    connection = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={"name": "Warehouse", "provider_type": "sqlite", "database_name": database_name},
        headers=auth_headers(owner_token),
    ).json()
    return workspace, connection


def policy_rules_url(workspace_id: str, connection_id: str) -> str:
    """Build the policy rule management endpoint URL for a connection."""

    return f"/workspaces/{workspace_id}/database-connections/{connection_id}/policy-rules"


def test_owner_creates_lists_and_deletes_rules(client: TestClient) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    table_rule = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": "salaries"},
        headers=auth_headers(owner_token),
    )
    column_rule = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_column", "table_name": "employees", "column_name": "ssn"},
        headers=auth_headers(owner_token),
    )
    listing = client.get(
        policy_rules_url(workspace["id"], connection["id"]),
        headers=auth_headers(owner_token),
    )

    assert table_rule.status_code == 201, table_rule.text
    assert column_rule.status_code == 201, column_rule.text
    assert listing.status_code == 200
    body = listing.json()
    assert body["database_connection_id"] == connection["id"]
    rules = body["rules"]
    assert [(rule["rule_type"], rule["table_name"], rule["column_name"]) for rule in rules] == [
        ("deny_table", "salaries", ""),
        ("deny_column", "employees", "ssn"),
    ]

    delete_response = client.delete(
        f"{policy_rules_url(workspace['id'], connection['id'])}/{rules[0]['id']}",
        headers=auth_headers(owner_token),
    )

    assert delete_response.status_code == 200
    remaining = delete_response.json()["rules"]
    assert [rule["id"] for rule in remaining] == [rules[1]["id"]]


def test_created_rules_are_normalized_to_lowercase(client: TestClient) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    response = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={
            "rule_type": "deny_column",
            "table_name": '  "Employees" ',
            "column_name": "SSN ",
        },
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 201, response.text
    rule = response.json()["rules"][0]
    assert rule["table_name"] == "employees"
    assert rule["column_name"] == "ssn"


def test_duplicate_rule_is_idempotent(client: TestClient, session: Session) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    payload = {"rule_type": "deny_table", "table_name": "salaries"}

    first = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json=payload,
        headers=auth_headers(owner_token),
    )
    # Same rule spelled differently still normalizes to the same row.
    second = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": " SALARIES "},
        headers=auth_headers(owner_token),
    )

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json()["rules"] == first.json()["rules"]
    assert session.query(DataAccessPolicyRule).count() == 1
    # Only the real creation is audited; the idempotent replay is not.
    assert (
        session.query(AuditLog)
        .filter_by(event_type="database_connection.policy_rule_created")
        .count()
        == 1
    )


def test_rule_validation_errors(client: TestClient, session: Session) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    missing_column = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_column", "table_name": "employees"},
        headers=auth_headers(owner_token),
    )
    column_on_table_rule = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": "employees", "column_name": "ssn"},
        headers=auth_headers(owner_token),
    )
    blank_table = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": "   "},
        headers=auth_headers(owner_token),
    )
    empty_table = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": ""},
        headers=auth_headers(owner_token),
    )
    unknown_rule_type = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "allow_table", "table_name": "employees"},
        headers=auth_headers(owner_token),
    )

    assert missing_column.status_code == 400
    assert column_on_table_rule.status_code == 400
    # Whitespace passes the schema's min_length but normalizes to empty.
    assert blank_table.status_code == 400
    assert empty_table.status_code == 422
    assert unknown_rule_type.status_code == 422
    assert session.query(DataAccessPolicyRule).count() == 0


def test_rule_management_requires_workspace_admin(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")
    created = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": "salaries"},
        headers=auth_headers(owner_token),
    )
    rule_id = created.json()["rules"][0]["id"]

    list_response = client.get(
        policy_rules_url(workspace["id"], connection["id"]),
        headers=auth_headers(member_token),
    )
    create_response = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": "orders"},
        headers=auth_headers(member_token),
    )
    delete_response = client.delete(
        f"{policy_rules_url(workspace['id'], connection['id'])}/{rule_id}",
        headers=auth_headers(member_token),
    )

    assert list_response.status_code == 403
    assert create_response.status_code == 403
    assert delete_response.status_code == 403
    # Nothing about the configured rules leaks to members.
    for response in (list_response, create_response, delete_response):
        assert "salaries" not in response.text
    assert session.query(DataAccessPolicyRule).count() == 1


def test_rule_management_returns_404_for_non_member(client: TestClient) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    outsider_token = register_and_get_token(client, "mallory@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    response = client.get(
        policy_rules_url(workspace["id"], connection["id"]),
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404


def test_admin_can_manage_rules(client: TestClient, session: Session) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    admin_token = register_and_get_token(client, "hopper@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="hopper@example.com",
        role=WorkspaceRole.ADMIN,
    )

    create_response = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": "salaries"},
        headers=auth_headers(admin_token),
    )

    assert create_response.status_code == 201, create_response.text


def test_delete_missing_rule_returns_404(client: TestClient) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    response = client.delete(
        f"{policy_rules_url(workspace['id'], connection['id'])}/{uuid4()}",
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 404


def test_delete_rule_of_other_connection_returns_404(client: TestClient) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)
    other_connection = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={"name": "Other", "provider_type": "sqlite", "database_name": ":memory:"},
        headers=auth_headers(owner_token),
    ).json()
    created = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_table", "table_name": "salaries"},
        headers=auth_headers(owner_token),
    )
    rule_id = created.json()["rules"][0]["id"]

    response = client.delete(
        f"{policy_rules_url(workspace['id'], other_connection['id'])}/{rule_id}",
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 404


def test_rule_create_and_delete_write_audit_logs(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection = create_workspace_with_connection(client, owner_token)

    created = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_column", "table_name": "employees", "column_name": "ssn"},
        headers=auth_headers(owner_token),
    )
    rule_id = created.json()["rules"][0]["id"]
    deleted = client.delete(
        f"{policy_rules_url(workspace['id'], connection['id'])}/{rule_id}",
        headers=auth_headers(owner_token),
    )

    assert deleted.status_code == 200
    expected_metadata = {
        "database_connection_id": connection["id"],
        "policy_rule_id": rule_id,
        "rule_type": "deny_column",
        "table_name": "employees",
        "column_name": "ssn",
    }
    created_log = (
        session.query(AuditLog)
        .filter_by(event_type="database_connection.policy_rule_created")
        .one()
    )
    assert created_log.metadata_json == expected_metadata
    deleted_log = (
        session.query(AuditLog)
        .filter_by(event_type="database_connection.policy_rule_deleted")
        .one()
    )
    assert deleted_log.metadata_json == expected_metadata


def stub_pipeline_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the real SQL pipeline (including its policy gate) with a canned LLM.

    Unlike the fully stubbed pipeline used elsewhere, this keeps schema
    discovery, policy evaluation, and execution real so the route test proves
    the management API feeds the enforcement path end to end.
    """

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        _request: LLMChatRequest,
    ) -> LLMChatResult:
        return LLMChatResult(
            content=(
                '{"sql":"SELECT country FROM orders ORDER BY country",'
                '"confidence":0.9,"explanation":"Lists countries by name."}'
            )
        )

    def pipeline_with_fake_llm(**kwargs: Any) -> Any:
        return run_sql_pipeline_skeleton(**kwargs, send_llm_chat=fake_send_chat)

    monkeypatch.setattr(
        "sql_assistant.api.routes.chat_messages.run_sql_pipeline_skeleton",
        pipeline_with_fake_llm,
    )


def prepare_policy_chat_environment(
    client: TestClient,
    session: Session,
    tmp_path: Path,
    owner_token: str,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Owner workspace + sqlite target + LLM provider + one deny_column rule."""

    target_database_path = tmp_path / "policy-target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as target_connection:
        target_connection.execute(
            text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT NOT NULL)")
        )
        target_connection.execute(text("INSERT INTO orders (country) VALUES ('TR'), ('US')"))
    target_engine.dispose()

    workspace, connection = create_workspace_with_connection(
        client,
        owner_token,
        database_name=str(target_database_path),
    )
    llm_connection = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(owner_token),
    ).json()
    rule_response = client.post(
        policy_rules_url(workspace["id"], connection["id"]),
        json={"rule_type": "deny_column", "table_name": "orders", "column_name": "country"},
        headers=auth_headers(owner_token),
    )
    assert rule_response.status_code == 201, rule_response.text
    return workspace, connection, str(llm_connection["id"])


def ask_question(
    client: TestClient,
    token: str,
    workspace_id: str,
    llm_connection_id: str,
    database_connection_id: str,
) -> dict[str, Any]:
    """Create a chat session for the token user and ask one question."""

    chat_session = client.post(
        f"/workspaces/{workspace_id}/sessions",
        json={"title": "Countries"},
        headers=auth_headers(token),
    ).json()
    response = client.post(
        f"/workspaces/{workspace_id}/sessions/{chat_session['id']}/ask",
        json={
            "question": "List countries",
            "llm_provider_connection_id": llm_connection_id,
            "database_connection_id": database_connection_id,
        },
        headers=auth_headers(token),
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_member_ask_is_policy_denied_end_to_end(
    client: TestClient,
    session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace, connection, llm_connection_id = prepare_policy_chat_environment(
        client, session, tmp_path, owner_token
    )
    add_workspace_member(session, workspace_id=workspace["id"], user_email="grace@example.com")
    stub_pipeline_llm(monkeypatch)

    body = ask_question(
        client, member_token, workspace["id"], llm_connection_id, connection["id"]
    )

    metadata = body["assistant_message"]["metadata"]
    assert metadata["query_pipeline_status"] == "policy_denied"
    assert metadata["sql_execution_status"] == "not_started"
    policy_metadata = metadata["data_access_policy"]
    assert policy_metadata["status"] == "denied"
    assert policy_metadata["rule_count"] == 1
    assert any("orders.country" in violation for violation in policy_metadata["violations"])
    assert "data access policy" in body["assistant_message"]["content"]


def test_owner_ask_bypasses_policy_end_to_end(
    client: TestClient,
    session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    workspace, connection, llm_connection_id = prepare_policy_chat_environment(
        client, session, tmp_path, owner_token
    )
    stub_pipeline_llm(monkeypatch)

    body = ask_question(
        client, owner_token, workspace["id"], llm_connection_id, connection["id"]
    )

    metadata = body["assistant_message"]["metadata"]
    assert metadata["query_pipeline_status"] == "answered"
    policy_metadata = metadata["data_access_policy"]
    assert policy_metadata["status"] == "allowed"
    assert policy_metadata["bypass_reason"] == "workspace_manager"
