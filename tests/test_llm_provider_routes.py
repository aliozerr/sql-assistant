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
from sql_assistant.platform.metadata.llm_provider_test_service import LLMProviderTestResult
from sql_assistant.platform.models import AuditLog, User, WorkspaceMember, WorkspaceRole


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


def add_workspace_member(
    session: Session,
    *,
    workspace_id: str,
    user_email: str,
    role: WorkspaceRole = WorkspaceRole.MEMBER,
) -> None:
    """Add an existing test user to a workspace with the given role."""

    user = session.query(User).filter_by(email=user_email).one()
    session.add(
        WorkspaceMember(
            workspace_id=UUID(workspace_id),
            user_id=user.id,
            role=role,
        ),
    )
    session.commit()


def test_create_llm_provider_connection_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000/llm-providers",
        json={
            "name": "OpenAI Production",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
    )

    assert response.status_code == 401


def test_create_llm_provider_connection_returns_secretless_response(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": " OpenAI   Production ",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["workspace_id"] == workspace["id"]
    assert body["name"] == "OpenAI Production"
    assert body["provider_type"] == "openai"
    assert body["default_model"] == "gpt-4.1"
    assert "api_key" not in body
    assert "encrypted_api_key" not in body
    audit_log = (
        session.query(AuditLog).filter_by(event_type="llm_provider_connection.created").one()
    )
    assert audit_log.metadata_json == {
        "llm_provider_connection_id": body["id"],
        "provider_type": "openai",
    }


def test_create_llm_provider_connection_requires_default_model(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI Production",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_create_openai_compatible_provider_requires_base_url(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "Compatible Gateway",
            "provider_type": "openai_compatible",
            "api_key": "sk-test-secret",
            "default_model": "custom-model",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_create_local_provider_without_api_key(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "Local Ollama",
            "provider_type": "local",
            "base_url": "http://localhost:11434/v1",
            "default_model": "llama3.1",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["provider_type"] == "local"
    assert body["base_url"] == "http://localhost:11434/v1"
    assert "api_key" not in body
    assert "encrypted_api_key" not in body


def test_create_local_provider_requires_base_url(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "Local model",
            "provider_type": "local",
            "default_model": "llama3.1",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_create_managed_provider_requires_api_key(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI no key",
            "provider_type": "openai",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_create_managed_provider_rejects_base_url(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI Production",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "base_url": "https://proxy.example.test",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_create_llm_provider_connection_rejects_duplicate_name(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    payload = {
        "name": "OpenAI Production",
        "provider_type": "openai",
        "api_key": "sk-test-secret",
        "default_model": "gpt-4.1",
    }

    first_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json=payload,
        headers=auth_headers(token),
    )
    duplicate_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={**payload, "name": " OpenAI   Production "},
        headers=auth_headers(token),
    )

    assert first_response.status_code == 201
    assert duplicate_response.status_code == 409


def test_update_llm_provider_connection_keeps_secret_for_same_endpoint_when_api_key_is_null(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )
    llm_provider_connection_id = create_response.json()["id"]

    response = client.patch(
        f"/workspaces/{workspace['id']}/llm-providers/{llm_provider_connection_id}",
        json={
            "name": " OpenAI   Renamed ",
            "provider_type": "openai",
            "api_key": None,
            "base_url": None,
            "default_model": "gpt-4.1-mini",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == llm_provider_connection_id
    assert body["name"] == "OpenAI Renamed"
    assert body["provider_type"] == "openai"
    assert body["default_model"] == "gpt-4.1-mini"
    assert "api_key" not in body
    audit_log = (
        session.query(AuditLog).filter_by(event_type="llm_provider_connection.updated").one()
    )
    assert audit_log.metadata_json == {
        "llm_provider_connection_id": llm_provider_connection_id,
        "provider_type": "openai",
        "api_key_updated": False,
    }


def test_update_provider_type_without_replacement_key_is_rejected(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    response = client.patch(
        f"/workspaces/{workspace['id']}/llm-providers/{create_response.json()['id']}",
        json={
            "name": "Attacker Gateway",
            "provider_type": "openai_compatible",
            "api_key": None,
            "base_url": "https://attacker.example.test/v1",
            "default_model": "custom-model",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert "new API key is required" in response.json()["detail"]


def test_update_openai_compatible_provider_requires_base_url(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    response = client.patch(
        f"/workspaces/{workspace['id']}/llm-providers/{create_response.json()['id']}",
        json={
            "name": "Compatible Gateway",
            "provider_type": "openai_compatible",
            "api_key": None,
            "base_url": None,
            "default_model": "custom-model",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_update_managed_provider_rejects_base_url(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    response = client.patch(
        f"/workspaces/{workspace['id']}/llm-providers/{create_response.json()['id']}",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": None,
            "base_url": "https://proxy.example.test",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_update_llm_provider_connection_rejects_duplicate_name(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    first_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "first-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )
    client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "Groq",
            "provider_type": "groq",
            "api_key": "second-secret",
            "default_model": "llama-3.3",
        },
        headers=auth_headers(token),
    )

    response = client.patch(
        f"/workspaces/{workspace['id']}/llm-providers/{first_response.json()['id']}",
        json={
            "name": " Groq ",
            "provider_type": "openai",
            "api_key": None,
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 409


def test_list_llm_provider_connections_returns_workspace_connections(
    client: TestClient,
) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    first_workspace = create_workspace(client, first_token, "Ada Analytics")
    second_workspace = create_workspace(client, second_token, "Grace Analytics")
    client.post(
        f"/workspaces/{first_workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "first-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(first_token),
    )
    client.post(
        f"/workspaces/{second_workspace['id']}/llm-providers",
        json={
            "name": "Anthropic",
            "provider_type": "anthropic",
            "api_key": "second-secret",
            "default_model": "claude-sonnet-4-5",
        },
        headers=auth_headers(second_token),
    )

    response = client.get(
        f"/workspaces/{first_workspace['id']}/llm-providers",
        headers=auth_headers(first_token),
    )

    assert response.status_code == 200
    assert [connection["name"] for connection in response.json()] == ["OpenAI"]
    assert response.json()[0]["default_model"] == "gpt-4.1"
    assert "base_url" in response.json()[0]
    assert "created_at" in response.json()[0]
    assert "api_key" not in response.json()[0]
    assert "encrypted_api_key" not in response.json()[0]


def test_list_llm_provider_connections_allows_workspace_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, owner_token, "Ada Analytics")
    client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "first-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(owner_token),
    )
    add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )

    response = client.get(
        f"/workspaces/{workspace['id']}/llm-providers",
        headers=auth_headers(member_token),
    )

    assert response.status_code == 200
    assert [connection["name"] for connection in response.json()] == ["OpenAI"]
    assert set(response.json()[0]) == {"id", "name", "provider_type", "is_active"}


def test_create_llm_provider_connection_rejects_workspace_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, owner_token, "Ada Analytics")
    add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI Production",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(member_token),
    )

    assert response.status_code == 403


def test_create_llm_provider_connection_rejects_workspace_non_member(
    client: TestClient,
) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI Production",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(second_token),
    )

    assert response.status_code == 404


def test_test_llm_provider_connection_returns_result_and_audit_log(
    client: TestClient,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )
    llm_provider_connection_id = create_response.json()["id"]

    def fake_check_llm_provider_connection(*_args: object) -> LLMProviderTestResult:
        """Return a deterministic provider check result for route tests."""

        return LLMProviderTestResult(
            is_successful=True,
            message="LLM provider connection succeeded.",
        )

    monkeypatch.setattr(
        "sql_assistant.api.routes.llm_providers.check_llm_provider_connection",
        fake_check_llm_provider_connection,
    )

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers/{llm_provider_connection_id}/test",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "is_successful": True,
        "message": "LLM provider connection succeeded.",
    }
    audit_log = session.query(AuditLog).filter_by(event_type="llm_provider_connection.tested").one()
    assert audit_log.metadata_json == {
        "llm_provider_connection_id": llm_provider_connection_id,
        "is_successful": True,
    }


def test_test_llm_provider_connection_returns_404_for_missing_connection(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers/00000000-0000-0000-0000-000000000000/test",
        headers=auth_headers(token),
    )

    assert response.status_code == 404


def test_delete_llm_provider_connection_removes_connection_and_logs_audit(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/llm-providers",
        json={
            "name": "OpenAI",
            "provider_type": "openai",
            "api_key": "sk-test-secret",
            "default_model": "gpt-4.1",
        },
        headers=auth_headers(token),
    )
    llm_provider_connection_id = create_response.json()["id"]

    response = client.delete(
        f"/workspaces/{workspace['id']}/llm-providers/{llm_provider_connection_id}",
        headers=auth_headers(token),
    )
    list_response = client.get(
        f"/workspaces/{workspace['id']}/llm-providers",
        headers=auth_headers(token),
    )

    assert response.status_code == 204
    assert list_response.json() == []
    audit_log = (
        session.query(AuditLog).filter_by(event_type="llm_provider_connection.deleted").one()
    )
    assert audit_log.metadata_json == {
        "llm_provider_connection_id": llm_provider_connection_id,
        "provider_type": "openai",
    }


def test_delete_llm_provider_connection_returns_404_for_missing_connection(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.delete(
        f"/workspaces/{workspace['id']}/llm-providers/00000000-0000-0000-0000-000000000000",
        headers=auth_headers(token),
    )

    assert response.status_code == 404
