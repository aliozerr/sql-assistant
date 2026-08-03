from __future__ import annotations

import smtplib
from collections.abc import Generator
from email.message import EmailMessage
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.api.routes import workspace_invitations as invitation_routes
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import AuditLog, User, Workspace, WorkspaceMember, WorkspaceRole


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


def register_and_get_token(client: TestClient, email: str = "ada@example.com") -> str:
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
    workspace_id: UUID,
    email: str,
    role: WorkspaceRole,
) -> WorkspaceMember:
    """Add a registered user to a workspace for route tests."""

    user = session.query(User).filter_by(email=email).one()
    membership = WorkspaceMember(
        workspace_id=workspace_id,
        user=user,
        role=role,
    )
    session.add(membership)
    session.commit()
    session.refresh(membership)
    return membership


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


def test_create_workspace_allows_same_name_for_different_users(client: TestClient) -> None:
    first_token = register_and_get_token(client, email="ada@example.com")
    second_token = register_and_get_token(client, email="grace@example.com")

    first_response = client.post(
        "/workspaces",
        json={"name": "Shared Analytics"},
        headers=auth_headers(first_token),
    )
    second_response = client.post(
        "/workspaces",
        json={"name": "Shared Analytics"},
        headers=auth_headers(second_token),
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 201
    assert first_response.json()["slug"] == "shared-analytics"
    assert second_response.json()["slug"] == "shared-analytics"
    assert first_response.json()["id"] != second_response.json()["id"]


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


def test_workspace_response_language_defaults_to_auto_and_round_trips(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client)
    headers = auth_headers(token)

    create_response = client.post(
        "/workspaces",
        json={"name": "Lang Analytics"},
        headers=headers,
    )
    workspace_id = create_response.json()["id"]

    assert create_response.status_code == 201
    assert create_response.json()["response_language"] == "auto"

    update_response = client.patch(
        f"/workspaces/{workspace_id}",
        json={"response_language": "tr"},
        headers=headers,
    )

    assert update_response.status_code == 200
    assert update_response.json()["response_language"] == "tr"
    # The setting round-trips through the list endpoint.
    list_response = client.get("/workspaces", headers=headers)
    assert list_response.json()[0]["response_language"] == "tr"
    audit_log = (
        session.query(AuditLog).filter_by(event_type="workspace.settings_updated").one()
    )
    assert audit_log.metadata_json == {"response_language": "tr"}

    revert_response = client.patch(
        f"/workspaces/{workspace_id}",
        json={"response_language": "auto"},
        headers=headers,
    )

    assert revert_response.status_code == 200
    assert revert_response.json()["response_language"] == "auto"


def test_workspace_response_language_rejects_unknown_value(client: TestClient) -> None:
    token = register_and_get_token(client)
    headers = auth_headers(token)
    workspace_id = client.post(
        "/workspaces",
        json={"name": "Lang Analytics"},
        headers=headers,
    ).json()["id"]

    response = client.patch(
        f"/workspaces/{workspace_id}",
        json={"response_language": "fr"},
        headers=headers,
    )

    assert response.status_code == 422


def test_workspace_llm_data_sharing_defaults_off_and_round_trips(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client)
    headers = auth_headers(token)
    created = client.post(
        "/workspaces",
        json={"name": "Private Analytics"},
        headers=headers,
    )
    workspace_id = created.json()["id"]

    assert created.status_code == 201
    assert created.json()["llm_schema_sample_sharing_enabled"] is False
    assert created.json()["llm_result_sharing_enabled"] is False
    assert created.json()["query_memory_embedding_sharing_enabled"] is False

    updated = client.patch(
        f"/workspaces/{workspace_id}",
        json={
            "llm_schema_sample_sharing_enabled": True,
            "llm_result_sharing_enabled": True,
            "query_memory_embedding_sharing_enabled": True,
        },
        headers=headers,
    )

    assert updated.status_code == 200
    assert updated.json()["llm_schema_sample_sharing_enabled"] is True
    assert updated.json()["llm_result_sharing_enabled"] is True
    assert updated.json()["query_memory_embedding_sharing_enabled"] is True
    audit_log = (
        session.query(AuditLog).filter_by(event_type="workspace.settings_updated").one()
    )
    assert audit_log.metadata_json == {
        "llm_schema_sample_sharing_enabled": True,
        "llm_result_sharing_enabled": True,
        "query_memory_embedding_sharing_enabled": True,
    }


def test_workspace_response_language_update_rejects_non_owner(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    member_token = register_and_get_token(client, email="member@example.com")
    workspace_id = UUID(
        client.post(
            "/workspaces",
            json={"name": "Lang Analytics"},
            headers=auth_headers(owner_token),
        ).json()["id"]
    )
    add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="member@example.com",
        role=WorkspaceRole.ADMIN,
    )

    response = client.patch(
        f"/workspaces/{workspace_id}",
        json={"response_language": "en"},
        headers=auth_headers(member_token),
    )

    assert response.status_code == 403


def test_workspace_admin_can_list_members(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    admin_token = register_and_get_token(client, email="admin@example.com")
    member_token = register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Member Admin Workspace"},
        headers=auth_headers(owner_token),
    )
    workspace_id = UUID(workspace_response.json()["id"])
    add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="admin@example.com",
        role=WorkspaceRole.ADMIN,
    )
    add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="member@example.com",
        role=WorkspaceRole.MEMBER,
    )

    response = client.get(
        f"/workspaces/{workspace_id}/members",
        headers=auth_headers(admin_token),
    )
    member_response = client.get(
        f"/workspaces/{workspace_id}/members",
        headers=auth_headers(member_token),
    )

    assert response.status_code == 200
    members = {member["email"]: member for member in response.json()}
    assert members["owner@example.com"]["role"] == "owner"
    assert members["admin@example.com"]["role"] == "admin"
    assert members["member@example.com"]["role"] == "member"
    assert member_response.status_code == 403


def test_workspace_owner_can_change_member_role(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Role Workspace"},
        headers=auth_headers(owner_token),
    )
    workspace_id = UUID(workspace_response.json()["id"])
    membership = add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="member@example.com",
        role=WorkspaceRole.MEMBER,
    )

    response = client.patch(
        f"/workspaces/{workspace_id}/members/{membership.id}",
        json={"role": "admin"},
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 200
    assert response.json()["email"] == "member@example.com"
    assert response.json()["role"] == "admin"
    session.refresh(membership)
    assert membership.role == WorkspaceRole.ADMIN
    audit_log = session.query(AuditLog).filter_by(
        event_type="workspace_member.role_changed",
    ).one()
    assert audit_log.metadata_json == {
        "membership_id": str(membership.id),
        "user_id": str(membership.user_id),
        "email": "member@example.com",
        "role": "admin",
    }


def test_workspace_member_role_update_rejects_non_owner_actors(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    admin_token = register_and_get_token(client, email="admin@example.com")
    member_token = register_and_get_token(client, email="member@example.com")
    outsider_token = register_and_get_token(client, email="outsider@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Role Boundary Workspace"},
        headers=auth_headers(owner_token),
    )
    workspace_id = UUID(workspace_response.json()["id"])
    admin_membership = add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="admin@example.com",
        role=WorkspaceRole.ADMIN,
    )
    member_membership = add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="member@example.com",
        role=WorkspaceRole.MEMBER,
    )

    admin_response = client.patch(
        f"/workspaces/{workspace_id}/members/{member_membership.id}",
        json={"role": "admin"},
        headers=auth_headers(admin_token),
    )
    member_response = client.patch(
        f"/workspaces/{workspace_id}/members/{admin_membership.id}",
        json={"role": "member"},
        headers=auth_headers(member_token),
    )
    outsider_response = client.patch(
        f"/workspaces/{workspace_id}/members/{member_membership.id}",
        json={"role": "admin"},
        headers=auth_headers(outsider_token),
    )

    assert admin_response.status_code == 403
    assert member_response.status_code == 403
    assert outsider_response.status_code == 404


def test_workspace_owner_cannot_assign_or_mutate_owner_role(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Owner Boundary Workspace"},
        headers=auth_headers(owner_token),
    )
    workspace_id = UUID(workspace_response.json()["id"])
    owner_membership = (
        session.query(WorkspaceMember)
        .filter_by(workspace_id=workspace_id, role=WorkspaceRole.OWNER)
        .one()
    )

    assign_owner_response = client.patch(
        f"/workspaces/{workspace_id}/members/{owner_membership.id}",
        json={"role": "owner"},
        headers=auth_headers(owner_token),
    )
    demote_owner_response = client.patch(
        f"/workspaces/{workspace_id}/members/{owner_membership.id}",
        json={"role": "member"},
        headers=auth_headers(owner_token),
    )
    remove_owner_response = client.delete(
        f"/workspaces/{workspace_id}/members/{owner_membership.id}",
        headers=auth_headers(owner_token),
    )

    assert assign_owner_response.status_code == 422
    assert demote_owner_response.status_code == 409
    assert remove_owner_response.status_code == 409
    session.refresh(owner_membership)
    assert owner_membership.role == WorkspaceRole.OWNER


def test_workspace_owner_can_remove_non_owner_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Removal Workspace"},
        headers=auth_headers(owner_token),
    )
    workspace_id = UUID(workspace_response.json()["id"])
    membership = add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="member@example.com",
        role=WorkspaceRole.MEMBER,
    )
    membership_id = membership.id

    response = client.delete(
        f"/workspaces/{workspace_id}/members/{membership_id}",
        headers=auth_headers(owner_token),
    )

    assert response.status_code == 204
    assert session.get(WorkspaceMember, membership_id) is None
    audit_log = session.query(AuditLog).filter_by(event_type="workspace_member.removed").one()
    assert audit_log.metadata_json == {
        "membership_id": str(membership_id),
        "user_id": str(membership.user_id),
        "email": "member@example.com",
        "role": "member",
    }


def test_workspace_member_removal_rejects_non_owner_actors(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    admin_token = register_and_get_token(client, email="admin@example.com")
    outsider_token = register_and_get_token(client, email="outsider@example.com")
    register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Removal Boundary Workspace"},
        headers=auth_headers(owner_token),
    )
    workspace_id = UUID(workspace_response.json()["id"])
    add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="admin@example.com",
        role=WorkspaceRole.ADMIN,
    )
    member_membership = add_workspace_member(
        session,
        workspace_id=workspace_id,
        email="member@example.com",
        role=WorkspaceRole.MEMBER,
    )

    admin_response = client.delete(
        f"/workspaces/{workspace_id}/members/{member_membership.id}",
        headers=auth_headers(admin_token),
    )
    outsider_response = client.delete(
        f"/workspaces/{workspace_id}/members/{member_membership.id}",
        headers=auth_headers(outsider_token),
    )

    assert admin_response.status_code == 403
    assert outsider_response.status_code == 404
    assert session.get(WorkspaceMember, member_membership.id) is not None


def test_delete_workspace_removes_owner_workspace(client: TestClient, session: Session) -> None:
    token = register_and_get_token(client)
    headers = auth_headers(token)
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Temporary Workspace"},
        headers=headers,
    )
    workspace_id = workspace_response.json()["id"]
    workspace_uuid = UUID(workspace_id)

    response = client.delete(f"/workspaces/{workspace_id}", headers=headers)

    assert response.status_code == 204
    assert session.get(Workspace, workspace_uuid) is None
    audit_log = session.query(AuditLog).filter_by(event_type="workspace.deleted").one()
    assert audit_log.workspace_id is None
    assert audit_log.metadata_json["workspace_id"] == workspace_id


def test_delete_workspace_rejects_non_owner_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    member_token = register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Shared Workspace"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    workspace_uuid = UUID(workspace_id)
    member = session.query(User).filter_by(email="member@example.com").one()
    session.add(
        WorkspaceMember(
            workspace_id=workspace_uuid,
            user=member,
            role=WorkspaceRole.MEMBER,
        ),
    )
    session.commit()

    response = client.delete(f"/workspaces/{workspace_id}", headers=auth_headers(member_token))

    assert response.status_code == 403
    assert session.get(Workspace, workspace_uuid) is not None


def test_workspace_admin_can_create_and_list_invitation(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(token),
    )
    workspace_id = workspace_response.json()["id"]

    create_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": " MEMBER@example.com ", "role": "member"},
        headers=auth_headers(token),
    )

    assert create_response.status_code == 201
    body = create_response.json()
    assert body["workspace_id"] == workspace_id
    assert body["email"] == "member@example.com"
    assert body["role"] == "member"
    assert body["status"] == "pending"
    assert body["invitation_token"]

    list_response = client.get(
        f"/workspaces/{workspace_id}/invitations",
        headers=auth_headers(token),
    )

    assert list_response.status_code == 200
    assert list_response.json()[0]["email"] == "member@example.com"
    assert list_response.json()[0]["invitation_token"] is None
    audit_log = (
        session.query(AuditLog)
        .filter_by(event_type="workspace_invitation.created")
        .one()
    )
    assert audit_log.metadata_json["email"] == "member@example.com"
    assert audit_log.metadata_json["email_delivery_status"] == "pending"
    assert "token" not in audit_log.metadata_json
    delivery_audit_log = (
        session.query(AuditLog)
        .filter_by(event_type="workspace_invitation.email_delivery")
        .one()
    )
    assert delivery_audit_log.metadata_json["status"] == "skipped"


def test_workspace_invitation_create_sends_email_when_smtp_is_configured(
    client: TestClient,
    settings: Settings,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            self.host = host
            self.port = port
            self.timeout = timeout

        def __enter__(self) -> FakeSmtp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            return None

        def send_message(self, message: EmailMessage) -> None:
            sent_messages.append(message)

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(token),
    )
    workspace_id = workspace_response.json()["id"]
    settings.email_from_address = "noreply@example.com"
    settings.smtp_host = "smtp.example.com"
    settings.frontend_base_url = "https://app.example.com"

    response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "member"},
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    invitation_token = response.json()["invitation_token"]
    assert sent_messages[0]["To"] == "member@example.com"
    assert "Ada Analytics" in sent_messages[0]["Subject"]
    assert (
        f"https://app.example.com/#invite/{invitation_token}"
        in sent_messages[0].get_body(("plain",)).get_content()
    )
    audit_log = (
        session.query(AuditLog)
        .filter_by(event_type="workspace_invitation.created")
        .one()
    )
    assert audit_log.metadata_json["email_delivery_status"] == "pending"
    delivery_audit_log = (
        session.query(AuditLog)
        .filter_by(event_type="workspace_invitation.email_delivery")
        .one()
    )
    assert delivery_audit_log.metadata_json["status"] == "sent"
    assert delivery_audit_log.metadata_json["error_code"] is None


def test_workspace_invitation_does_not_send_email_before_audit_succeeds(
    client: TestClient,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            self.host = host
            self.port = port
            self.timeout = timeout

        def __enter__(self) -> FakeSmtp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            return None

        def send_message(self, message: EmailMessage) -> None:
            sent_messages.append(message)

    def fail_audit(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("audit failed")

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    monkeypatch.setattr(invitation_routes, "create_audit_log", fail_audit)
    owner_token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    settings.email_from_address = "noreply@example.com"
    settings.smtp_host = "smtp.example.com"
    settings.frontend_base_url = "https://app.example.com"

    with pytest.raises(RuntimeError, match="audit failed"):
        client.post(
            f"/workspaces/{workspace_id}/invitations",
            json={"email": "member@example.com", "role": "member"},
            headers=auth_headers(owner_token),
        )

    assert sent_messages == []


def test_workspace_invitation_does_not_send_email_before_commit_succeeds(
    client: TestClient,
    settings: Settings,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent_messages: list[EmailMessage] = []

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            self.host = host
            self.port = port
            self.timeout = timeout

        def __enter__(self) -> FakeSmtp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            return None

        def send_message(self, message: EmailMessage) -> None:
            sent_messages.append(message)

    def fail_commit() -> None:
        raise RuntimeError("commit failed")

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)
    owner_token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    settings.email_from_address = "noreply@example.com"
    settings.smtp_host = "smtp.example.com"
    settings.frontend_base_url = "https://app.example.com"
    monkeypatch.setattr(session, "commit", fail_commit)

    with pytest.raises(RuntimeError, match="commit failed"):
        client.post(
            f"/workspaces/{workspace_id}/invitations",
            json={"email": "member@example.com", "role": "member"},
            headers=auth_headers(owner_token),
        )

    assert sent_messages == []


def test_workspace_invitation_token_lookup_and_accept_adds_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    member_token = register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    create_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "admin"},
        headers=auth_headers(owner_token),
    )
    invitation_token = create_response.json()["invitation_token"]

    lookup_response = client.get(f"/workspace-invitations/{invitation_token}")

    assert lookup_response.status_code == 200
    assert lookup_response.json()["workspace_name"] == "Ada Analytics"
    assert lookup_response.json()["email"] == "member@example.com"
    assert lookup_response.json()["role"] == "admin"

    accept_response = client.post(
        f"/workspace-invitations/{invitation_token}/accept",
        headers=auth_headers(member_token),
    )

    assert accept_response.status_code == 200
    assert accept_response.json()["workspace"]["role"] == "admin"
    assert accept_response.json()["invitation"]["status"] == "accepted"
    member = session.query(User).filter_by(email="member@example.com").one()
    membership = (
        session.query(WorkspaceMember)
        .filter_by(workspace_id=UUID(workspace_id), user_id=member.id)
        .one()
    )
    assert membership.role == WorkspaceRole.ADMIN
    audit_log = (
        session.query(AuditLog)
        .filter_by(event_type="workspace_invitation.accepted")
        .one()
    )
    assert audit_log.metadata_json["role"] == "admin"


def test_workspace_invitation_rejects_duplicate_pending_invitation(
    client: TestClient,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    first_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "member"},
        headers=auth_headers(owner_token),
    )
    second_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": " MEMBER@example.com ", "role": "member"},
        headers=auth_headers(owner_token),
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_workspace_invitation_accept_is_idempotent_for_invited_user(
    client: TestClient,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    member_token = register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    create_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "member"},
        headers=auth_headers(owner_token),
    )
    invitation_token = create_response.json()["invitation_token"]

    first_accept_response = client.post(
        f"/workspace-invitations/{invitation_token}/accept",
        headers=auth_headers(member_token),
    )
    second_accept_response = client.post(
        f"/workspace-invitations/{invitation_token}/accept",
        headers=auth_headers(member_token),
    )

    assert first_accept_response.status_code == 200
    assert second_accept_response.status_code == 200
    assert second_accept_response.json()["workspace"]["role"] == "member"
    assert second_accept_response.json()["invitation"]["status"] == "accepted"


def test_workspace_invitation_rejects_non_admin_creator(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    member_token = register_and_get_token(client, email="member@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    member = session.query(User).filter_by(email="member@example.com").one()
    session.add(
        WorkspaceMember(
            workspace_id=UUID(workspace_id),
            user=member,
            role=WorkspaceRole.MEMBER,
        ),
    )
    session.commit()

    response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "new@example.com", "role": "member"},
        headers=auth_headers(member_token),
    )

    assert response.status_code == 403


def test_workspace_invitation_rejects_non_member_creator(client: TestClient) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    outsider_token = register_and_get_token(client, email="outsider@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]

    response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "new@example.com", "role": "member"},
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404


def test_workspace_invitation_rejects_non_member_list(client: TestClient) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    outsider_token = register_and_get_token(client, email="outsider@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]

    response = client.get(
        f"/workspaces/{workspace_id}/invitations",
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404


def test_workspace_invitation_rejects_non_member_revoke(client: TestClient) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    outsider_token = register_and_get_token(client, email="outsider@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    create_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "member"},
        headers=auth_headers(owner_token),
    )
    invitation_id = create_response.json()["id"]

    response = client.delete(
        f"/workspaces/{workspace_id}/invitations/{invitation_id}",
        headers=auth_headers(outsider_token),
    )

    assert response.status_code == 404


def test_workspace_invitation_rejects_email_mismatch(client: TestClient) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    other_token = register_and_get_token(client, email="other@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    create_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "member"},
        headers=auth_headers(owner_token),
    )
    invitation_token = create_response.json()["invitation_token"]

    response = client.post(
        f"/workspace-invitations/{invitation_token}/accept",
        headers=auth_headers(other_token),
    )

    assert response.status_code == 403


def test_workspace_invitation_can_be_revoked(client: TestClient) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    create_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "member"},
        headers=auth_headers(owner_token),
    )
    invitation_id = create_response.json()["id"]
    invitation_token = create_response.json()["invitation_token"]

    revoke_response = client.delete(
        f"/workspaces/{workspace_id}/invitations/{invitation_id}",
        headers=auth_headers(owner_token),
    )
    accept_response = client.post(
        f"/workspace-invitations/{invitation_token}/accept",
        headers=auth_headers(register_and_get_token(client, email="member@example.com")),
    )

    assert revoke_response.status_code == 200
    assert revoke_response.json()["status"] == "revoked"
    assert accept_response.status_code == 410


def test_workspace_invitation_list_hides_revoked_invitation(client: TestClient) -> None:
    owner_token = register_and_get_token(client, email="owner@example.com")
    workspace_response = client.post(
        "/workspaces",
        json={"name": "Ada Analytics"},
        headers=auth_headers(owner_token),
    )
    workspace_id = workspace_response.json()["id"]
    create_response = client.post(
        f"/workspaces/{workspace_id}/invitations",
        json={"email": "member@example.com", "role": "member"},
        headers=auth_headers(owner_token),
    )
    invitation_id = create_response.json()["id"]

    revoke_response = client.delete(
        f"/workspaces/{workspace_id}/invitations/{invitation_id}",
        headers=auth_headers(owner_token),
    )
    list_response = client.get(
        f"/workspaces/{workspace_id}/invitations",
        headers=auth_headers(owner_token),
    )

    assert revoke_response.status_code == 200
    assert list_response.status_code == 200
    assert list_response.json() == []
