from __future__ import annotations

from collections.abc import Generator
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.auth.service import get_user_by_email
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import (
    DatabaseConnection,
    DatabaseProviderType,
    LLMProviderConnection,
    LLMProviderType,
    PlatformRole,
    UsageEventStatus,
    UsageOperationType,
    User,
    WorkspaceMember,
    WorkspaceRole,
)
from sql_assistant.platform.observability.audit_service import create_audit_log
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


def create_workspace(client: TestClient, token: str, name: str) -> dict[str, object]:
    response = client.post("/workspaces", json={"name": name}, headers=auth_headers(token))
    assert response.status_code == 201, response.text
    return dict(response.json())


def bootstrap_user(
    client: TestClient,
    session: Session,
    email: str,
    role: PlatformRole = PlatformRole.USER,
) -> tuple[str, UUID]:
    """Register a verified user, assign a platform role, and return token + id."""

    token = register_and_get_token(client, email)
    user = get_user_by_email(session, email)
    assert user is not None
    user.platform_role = role
    session.commit()
    return token, user.id


# ---------------------------------------------------------------------------
# Role matrix — read endpoints
# ---------------------------------------------------------------------------

READ_ENDPOINTS = [
    ("get", "/platform/overview"),
    ("get", "/platform/users"),
    ("get", "/platform/audit-events"),
]


@pytest.mark.parametrize(("method", "path"), READ_ENDPOINTS)
def test_read_endpoints_require_authentication(
    client: TestClient, method: str, path: str
) -> None:
    response = client.request(method, path)
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path"), READ_ENDPOINTS)
def test_read_endpoints_reject_ordinary_users(
    client: TestClient, session: Session, method: str, path: str
) -> None:
    token, _ = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)
    response = client.request(method, path, headers=auth_headers(token))
    assert response.status_code == 403


@pytest.mark.parametrize(("method", "path"), READ_ENDPOINTS)
def test_read_endpoints_allow_auditor(
    client: TestClient, session: Session, method: str, path: str
) -> None:
    token, _ = bootstrap_user(
        client, session, "auditor@example.com", PlatformRole.PLATFORM_AUDITOR
    )
    response = client.request(method, path, headers=auth_headers(token))
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(("method", "path"), READ_ENDPOINTS)
def test_read_endpoints_allow_admin(
    client: TestClient, session: Session, method: str, path: str
) -> None:
    token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    response = client.request(method, path, headers=auth_headers(token))
    assert response.status_code == 200, response.text


def test_user_detail_role_matrix(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    auditor_token, _ = bootstrap_user(
        client, session, "auditor@example.com", PlatformRole.PLATFORM_AUDITOR
    )
    user_token, target_id = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)

    path = f"/platform/users/{target_id}"
    assert client.get(path).status_code == 401
    assert client.get(path, headers=auth_headers(user_token)).status_code == 403
    assert client.get(path, headers=auth_headers(auditor_token)).status_code == 200
    assert client.get(path, headers=auth_headers(admin_token)).status_code == 200


# ---------------------------------------------------------------------------
# Role matrix — write endpoints (auditor is read-only ⇒ 403)
# ---------------------------------------------------------------------------


def test_write_endpoints_reject_auditor_and_user(client: TestClient, session: Session) -> None:
    auditor_token, _ = bootstrap_user(
        client, session, "auditor@example.com", PlatformRole.PLATFORM_AUDITOR
    )
    user_token, _ = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)
    _, target_id = bootstrap_user(client, session, "target@example.com", PlatformRole.USER)

    write_calls = [
        ("post", f"/platform/users/{target_id}/deactivate"),
        ("post", f"/platform/users/{target_id}/reactivate"),
        ("post", f"/platform/users/{target_id}/auditor-role"),
        ("delete", f"/platform/users/{target_id}/auditor-role"),
        ("delete", f"/platform/workspaces/{uuid4()}/members/{target_id}"),
    ]
    for method, path in write_calls:
        assert client.request(method, path).status_code == 401, path
        for token in (user_token, auditor_token):
            response = client.request(method, path, headers=auth_headers(token))
            assert response.status_code == 403, f"{path} expected 403, got {response.status_code}"


# ---------------------------------------------------------------------------
# Suspension is fail-closed against an already-issued token
# ---------------------------------------------------------------------------


def test_deactivation_rejects_existing_token_and_reactivation_restores(
    client: TestClient, session: Session
) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    user_token, user_id = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)

    # The user's token works before suspension.
    assert client.get("/workspaces", headers=auth_headers(user_token)).status_code == 200

    deactivate = client.post(
        f"/platform/users/{user_id}/deactivate", headers=auth_headers(admin_token)
    )
    assert deactivate.status_code == 200, deactivate.text
    assert deactivate.json()["is_active"] is False

    # The SAME (still cryptographically valid) token is now rejected everywhere.
    assert client.get("/workspaces", headers=auth_headers(user_token)).status_code == 401

    reactivate = client.post(
        f"/platform/users/{user_id}/reactivate", headers=auth_headers(admin_token)
    )
    assert reactivate.status_code == 200, reactivate.text
    assert reactivate.json()["is_active"] is True

    # Reactivation restores access for the original token.
    assert client.get("/workspaces", headers=auth_headers(user_token)).status_code == 200


def test_admin_cannot_deactivate_self(client: TestClient, session: Session) -> None:
    admin_token, admin_id = bootstrap_user(
        client, session, "admin@example.com", PlatformRole.ADMIN
    )
    response = client.post(
        f"/platform/users/{admin_id}/deactivate", headers=auth_headers(admin_token)
    )
    assert response.status_code == 400
    # The admin is still active and can still use the console.
    assert client.get("/platform/overview", headers=auth_headers(admin_token)).status_code == 200


def test_deactivate_unknown_user_is_404(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    response = client.post(
        f"/platform/users/{uuid4()}/deactivate", headers=auth_headers(admin_token)
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Overview aggregation against seeded usage events
# ---------------------------------------------------------------------------


def test_overview_aggregates_counts_and_usage(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    bootstrap_user(client, session, "member@example.com", PlatformRole.USER)
    workspace_body = create_workspace(client, admin_token, "Ada Analytics")
    workspace = get_workspace_by_id(session, UUID(str(workspace_body["id"])))
    assert workspace is not None

    session.add_all(
        [
            DatabaseConnection(
                workspace_id=workspace.id,
                name="warehouse",
                provider_type=DatabaseProviderType.POSTGRESQL,
                database_name="analytics",
                encrypted_password="enc",
            ),
            LLMProviderConnection(
                workspace_id=workspace.id,
                name="primary-llm",
                provider_type=LLMProviderType.OPENAI,
                encrypted_api_key="enc",
            ),
        ]
    )
    for input_tokens, output_tokens, status in (
        (100, 25, UsageEventStatus.SUCCEEDED),
        (100, 25, UsageEventStatus.SUCCEEDED),
    ):
        create_usage_event(
            session,
            workspace=workspace,
            operation_type=UsageOperationType.SQL_GENERATION,
            status=status,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
        )
    create_usage_event(
        session,
        workspace=workspace,
        operation_type=UsageOperationType.ANSWER_SYNTHESIS,
        status=UsageEventStatus.FAILED,
        input_tokens=10,
        output_tokens=0,
    )
    session.commit()

    response = client.get("/platform/overview", headers=auth_headers(admin_token))
    assert response.status_code == 200, response.text
    body = response.json()

    assert body["totals"] == {
        "user_count": 2,
        "active_user_count": 2,
        "workspace_count": 1,
        "database_connection_count": 1,
        "llm_connection_count": 1,
    }

    assert body["usage_window_days"] == 30
    daily = body["daily_usage"]
    assert len(daily) == 30
    today_bucket = daily[-1]
    assert today_bucket["call_count"] == 3
    assert today_bucket["input_tokens"] == 210
    assert today_bucket["output_tokens"] == 50
    assert today_bucket["error_count"] == 1
    # Every earlier day in the dense window is zero-filled.
    assert all(day["call_count"] == 0 for day in daily[:-1])

    assert body["operation_window_days"] == 7
    assert body["operation_breakdown"] == [
        {"operation_type": "sql_generation", "count": 2},
        {"operation_type": "answer_synthesis", "count": 1},
    ]


def test_overview_active_user_count_excludes_suspended(
    client: TestClient, session: Session
) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    _, user_id = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)
    client.post(f"/platform/users/{user_id}/deactivate", headers=auth_headers(admin_token))

    body = client.get("/platform/overview", headers=auth_headers(admin_token)).json()
    assert body["totals"]["user_count"] == 2
    assert body["totals"]["active_user_count"] == 1


# ---------------------------------------------------------------------------
# User list + detail
# ---------------------------------------------------------------------------


def test_user_list_filters_by_email_and_active_state(
    client: TestClient, session: Session
) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    _, ada_id = bootstrap_user(client, session, "ada@lovelace.dev", PlatformRole.USER)
    bootstrap_user(client, session, "grace@hopper.dev", PlatformRole.USER)
    client.post(f"/platform/users/{ada_id}/deactivate", headers=auth_headers(admin_token))

    all_users = client.get("/platform/users", headers=auth_headers(admin_token)).json()
    assert all_users["total"] == 3

    lovelace = client.get(
        "/platform/users", params={"email": "lovelace"}, headers=auth_headers(admin_token)
    ).json()
    assert lovelace["total"] == 1
    assert lovelace["users"][0]["email"] == "ada@lovelace.dev"
    assert lovelace["users"][0]["is_active"] is False

    active_only = client.get(
        "/platform/users", params={"is_active": True}, headers=auth_headers(admin_token)
    ).json()
    active_emails = {row["email"] for row in active_only["users"]}
    assert "ada@lovelace.dev" not in active_emails
    assert active_only["total"] == 2


def test_user_detail_reports_memberships_and_counts(
    client: TestClient, session: Session
) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    member_token, member_id = bootstrap_user(
        client, session, "member@example.com", PlatformRole.USER
    )
    workspace_body = create_workspace(client, member_token, "Member Space")

    detail = client.get(
        f"/platform/users/{member_id}", headers=auth_headers(admin_token)
    ).json()
    assert detail["email"] == "member@example.com"
    assert detail["workspace_count"] == 1
    assert detail["memberships"] == [
        {
            "workspace_id": str(workspace_body["id"]),
            "workspace_name": "Member Space",
            "role": "owner",
        }
    ]
    assert detail["usage"]["window_days"] == 30
    assert detail["usage"]["call_count"] == 0
    assert detail["chat_session_count"] == 0


# ---------------------------------------------------------------------------
# Audit explorer — filters + whitelist projection leak assertions
# ---------------------------------------------------------------------------


def test_audit_explorer_projects_only_whitelisted_metadata(
    client: TestClient, session: Session
) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    actor = get_user_by_email(session, "admin@example.com")
    assert actor is not None

    # Craft an audit event whose metadata mixes safe keys with sensitive
    # free-text keys the projection must drop.
    create_audit_log(
        session,
        event_type="chat_query.completed",
        user=actor,
        metadata={
            "generated_sql_hash": "abc123",
            "execution_status": "succeeded",
            "row_count": 42,
            "question": "SELECT secret customer emails from users",
            "answer": "Ada Lovelace earns 999999",
            "sql": "SELECT email FROM customers WHERE ssn = '123'",
            "workspace_name": "Top Secret Workspace",
            "nested": {"still": "leaks?"},
        },
    )
    session.commit()

    body = client.get(
        "/platform/audit-events",
        params={"event_type_prefix": "chat_query.completed"},
        headers=auth_headers(admin_token),
    ).json()
    assert body["total"] == 1
    summary = body["events"][0]["metadata_summary"]
    assert summary == {
        "generated_sql_hash": "abc123",
        "execution_status": "succeeded",
        "row_count": 42,
    }
    # The sensitive free-text values never appear anywhere in the response.
    raw = str(body)
    for forbidden in (
        "secret customer emails",
        "Ada Lovelace earns",
        "ssn",
        "Top Secret Workspace",
        "still",
        "leaks",
        "question",
        "answer",
        "workspace_name",
    ):
        assert forbidden not in raw, forbidden


def test_audit_explorer_filters(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    other_token, other_id = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)
    # Give the "other" user their own workspace + login/audit history.
    workspace_body = create_workspace(client, other_token, "Other Space")
    other = get_user_by_email(session, "user@example.com")
    assert other is not None

    create_audit_log(session, event_type="platform_admin.user_reactivated", user=other)
    session.commit()

    by_user = client.get(
        "/platform/audit-events",
        params={"user_id": str(other_id)},
        headers=auth_headers(admin_token),
    ).json()
    assert by_user["total"] >= 1
    assert all(row["user_id"] == str(other_id) for row in by_user["events"])

    by_prefix = client.get(
        "/platform/audit-events",
        params={"event_type_prefix": "platform_admin."},
        headers=auth_headers(admin_token),
    ).json()
    assert by_prefix["total"] == 1
    assert by_prefix["events"][0]["event_type"] == "platform_admin.user_reactivated"

    by_workspace = client.get(
        "/platform/audit-events",
        params={"workspace_id": str(workspace_body["id"])},
        headers=auth_headers(admin_token),
    ).json()
    assert by_workspace["total"] >= 1
    assert all(row["workspace_id"] == str(workspace_body["id"]) for row in by_workspace["events"])


# ---------------------------------------------------------------------------
# Auditor-role grant / revoke
# ---------------------------------------------------------------------------


def test_admin_grants_and_revokes_auditor_role(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    _, user_id = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)

    grant = client.post(
        f"/platform/users/{user_id}/auditor-role", headers=auth_headers(admin_token)
    )
    assert grant.status_code == 200, grant.text
    assert grant.json()["platform_role"] == "platform_auditor"
    assert session.get(User, user_id).platform_role == PlatformRole.PLATFORM_AUDITOR

    revoke = client.delete(
        f"/platform/users/{user_id}/auditor-role", headers=auth_headers(admin_token)
    )
    assert revoke.status_code == 200, revoke.text
    assert revoke.json()["platform_role"] == "user"
    assert session.get(User, user_id).platform_role == PlatformRole.USER


def test_auditor_role_endpoint_refuses_to_touch_admin(
    client: TestClient, session: Session
) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    _, other_admin_id = bootstrap_user(client, session, "boss@example.com", PlatformRole.ADMIN)

    grant = client.post(
        f"/platform/users/{other_admin_id}/auditor-role", headers=auth_headers(admin_token)
    )
    assert grant.status_code == 409
    # The other admin keeps the admin role.
    assert session.get(User, other_admin_id).platform_role == PlatformRole.ADMIN


def test_role_change_is_audited(client: TestClient, session: Session) -> None:
    admin_token, admin_id = bootstrap_user(
        client, session, "admin@example.com", PlatformRole.ADMIN
    )
    _, user_id = bootstrap_user(client, session, "user@example.com", PlatformRole.USER)
    client.post(f"/platform/users/{user_id}/auditor-role", headers=auth_headers(admin_token))

    events = client.get(
        "/platform/audit-events",
        params={"event_type_prefix": "platform_admin.auditor_role_granted"},
        headers=auth_headers(admin_token),
    ).json()
    assert events["total"] == 1
    event = events["events"][0]
    assert event["user_id"] == str(admin_id)
    assert event["metadata_summary"] == {
        "actor_user_id": str(admin_id),
        "target_user_id": str(user_id),
        "previous_role": "user",
        "new_role": "platform_auditor",
    }


# ---------------------------------------------------------------------------
# Workspace membership removal — last-owner guard
# ---------------------------------------------------------------------------


def test_remove_last_owner_is_rejected(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    owner_token, owner_id = bootstrap_user(client, session, "owner@example.com", PlatformRole.USER)
    workspace_body = create_workspace(client, owner_token, "Solo Space")

    response = client.delete(
        f"/platform/workspaces/{workspace_body['id']}/members/{owner_id}",
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 409
    # The owner membership survives.
    membership = session.scalars(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == UUID(str(workspace_body["id"])),
            WorkspaceMember.user_id == owner_id,
        )
    ).one()
    assert membership is not None


def test_remove_non_owner_member_succeeds(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    owner_token, _ = bootstrap_user(client, session, "owner@example.com", PlatformRole.USER)
    _, member_id = bootstrap_user(client, session, "member@example.com", PlatformRole.USER)
    workspace_body = create_workspace(client, owner_token, "Team Space")
    workspace_id = UUID(str(workspace_body["id"]))

    # Add the member directly (invitation flow is out of scope for this test).
    session.add(
        WorkspaceMember(
            workspace_id=workspace_id,
            user_id=member_id,
            role=WorkspaceRole.MEMBER,
        )
    )
    session.commit()

    response = client.delete(
        f"/platform/workspaces/{workspace_id}/members/{member_id}",
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "workspace_id": str(workspace_id),
        "user_id": str(member_id),
        "role": "member",
        "removed": True,
    }
    remaining = session.scalars(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == member_id,
        )
    ).one_or_none()
    assert remaining is None


def test_remove_unknown_membership_is_404(client: TestClient, session: Session) -> None:
    admin_token, _ = bootstrap_user(client, session, "admin@example.com", PlatformRole.ADMIN)
    response = client.delete(
        f"/platform/workspaces/{uuid4()}/members/{uuid4()}",
        headers=auth_headers(admin_token),
    )
    assert response.status_code == 404


def test_member_removal_records_platform_audit_event(
    client: TestClient, session: Session
) -> None:
    admin_token, admin_id = bootstrap_user(
        client, session, "admin@example.com", PlatformRole.ADMIN
    )
    owner_token, _ = bootstrap_user(client, session, "owner@example.com", PlatformRole.USER)
    _, member_id = bootstrap_user(client, session, "member@example.com", PlatformRole.USER)
    workspace_body = create_workspace(client, owner_token, "Audited Space")
    workspace_id = UUID(str(workspace_body["id"]))
    session.add(
        WorkspaceMember(workspace_id=workspace_id, user_id=member_id, role=WorkspaceRole.MEMBER)
    )
    session.commit()

    client.delete(
        f"/platform/workspaces/{workspace_id}/members/{member_id}",
        headers=auth_headers(admin_token),
    )

    events = client.get(
        "/platform/audit-events",
        params={"event_type_prefix": "platform_admin.workspace_member_removed"},
        headers=auth_headers(admin_token),
    ).json()
    assert events["total"] == 1
    event = events["events"][0]
    assert event["workspace_id"] == str(workspace_id)
    assert event["metadata_summary"]["actor_user_id"] == str(admin_id)
    assert event["metadata_summary"]["target_user_id"] == str(member_id)
    assert event["metadata_summary"]["membership_role"] == "member"
