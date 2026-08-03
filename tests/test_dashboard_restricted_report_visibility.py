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
from sql_assistant.platform.models import User, WorkspaceMember, WorkspaceRole


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db_session:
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


def _register_verified(client: TestClient, email: str) -> dict[str, str]:
    register = client.post(
        "/auth/register", json={"email": email, "password": "Correct-password1!"}
    )
    assert register.status_code == 201, register.text
    code = register.json()["email_verification_code"]
    verify = client.post("/auth/verify-email", json={"email": email, "code": code})
    return {"Authorization": f"Bearer {verify.json()['access_token']}"}


def _add_member(session: Session, workspace_id: str, email: str) -> UUID:
    user = session.query(User).filter_by(email=email).one()
    session.add(
        WorkspaceMember(
            workspace_id=UUID(workspace_id),
            user_id=user.id,
            role=WorkspaceRole.MEMBER,
        )
    )
    session.commit()
    return user.id


def _connection(client: TestClient, headers: dict[str, str], wid: str, name: str) -> str:
    response = client.post(
        f"/workspaces/{wid}/database-connections",
        json={"name": name, "provider_type": "sqlite", "database_name": ":memory:"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _saved_report(
    client: TestClient, headers: dict[str, str], wid: str, name: str, connection_id: str
) -> str:
    response = client.post(
        f"/workspaces/{wid}/saved-reports",
        json={
            "name": name,
            "question": "What is one?",
            "database_connection_id": connection_id,
            "generated_sql": "SELECT 1 AS n",
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _restrict(client: TestClient, headers: dict[str, str], wid: str, connection_id: str) -> None:
    response = client.put(
        f"/workspaces/{wid}/database-connections/{connection_id}/access",
        json={"access_restricted": True},
        headers=headers,
    )
    assert response.status_code == 200, response.text


def _environment(
    client: TestClient, session: Session
) -> tuple[dict[str, str], dict[str, str], str, str, str, str, str]:
    """Owner + member workspace with one open and one restricted connection."""

    owner_headers = _register_verified(client, "owner@example.com")
    member_headers = _register_verified(client, "member@example.com")
    workspace = client.post("/workspaces", json={"name": "Dash Co"}, headers=owner_headers).json()
    wid = str(workspace["id"])
    member_user_id = _add_member(session, wid, "member@example.com")

    open_connection = _connection(client, owner_headers, wid, "open-db")
    restricted_connection = _connection(client, owner_headers, wid, "restricted-db")
    _restrict(client, owner_headers, wid, restricted_connection)

    open_report = _saved_report(client, owner_headers, wid, "Open", open_connection)
    secret_report = _saved_report(client, owner_headers, wid, "Secret", restricted_connection)

    dashboard = client.post(
        f"/workspaces/{wid}/dashboards",
        json={"name": "Overview", "saved_report_ids": [open_report, secret_report]},
        headers=owner_headers,
    )
    assert dashboard.status_code == 201, dashboard.text
    return (
        owner_headers,
        member_headers,
        wid,
        str(dashboard.json()["id"]),
        open_report,
        secret_report,
        str(member_user_id),
    )


def test_dashboard_listing_hides_restricted_report_ids_from_a_member(
    client: TestClient, session: Session
) -> None:
    owner_headers, member_headers, wid, _, open_report, secret_report, _ = _environment(
        client, session
    )

    # The saved-report API already hides the restricted report from the member.
    member_reports = client.get(f"/workspaces/{wid}/saved-reports", headers=member_headers)
    assert member_reports.status_code == 200
    assert {r["id"] for r in member_reports.json()} == {open_report}

    listing = client.get(f"/workspaces/{wid}/dashboards", headers=member_headers)
    assert listing.status_code == 200
    item_ids = [item["saved_report_id"] for item in listing.json()[0]["items"]]

    # The hidden item is absent, not redacted.
    assert item_ids == [open_report]
    assert secret_report not in listing.text

    # The owner still sees both.
    owner_listing = client.get(f"/workspaces/{wid}/dashboards", headers=owner_headers)
    owner_item_ids = [item["saved_report_id"] for item in owner_listing.json()[0]["items"]]
    assert owner_item_ids == [open_report, secret_report]


def test_dashboard_create_response_hides_restricted_report_ids(
    client: TestClient, session: Session
) -> None:
    _, member_headers, wid, _, open_report, secret_report, _ = _environment(client, session)

    created = client.post(
        f"/workspaces/{wid}/dashboards",
        json={"name": "Member view", "saved_report_ids": [open_report, secret_report]},
        headers=member_headers,
    )

    assert created.status_code == 201, created.text
    assert [item["saved_report_id"] for item in created.json()["items"]] == [open_report]
    assert secret_report not in created.text


def test_dashboard_patch_response_hides_restricted_report_ids(
    client: TestClient, session: Session
) -> None:
    _, member_headers, wid, dashboard_id, open_report, secret_report, _ = _environment(
        client, session
    )

    patched = client.patch(
        f"/workspaces/{wid}/dashboards/{dashboard_id}",
        json={"name": "Renamed", "saved_report_ids": [open_report, secret_report]},
        headers=member_headers,
    )

    assert patched.status_code == 200, patched.text
    assert [item["saved_report_id"] for item in patched.json()["items"]] == [open_report]
    assert secret_report not in patched.text


def test_granting_connection_access_reveals_the_dashboard_item(
    client: TestClient, session: Session
) -> None:
    owner_headers, member_headers, wid, _, open_report, secret_report, member_user_id = (
        _environment(client, session)
    )
    connections = client.get(
        f"/workspaces/{wid}/database-connections", headers=owner_headers
    ).json()
    restricted_id = next(c["id"] for c in connections if c["name"] == "restricted-db")

    grant = client.post(
        f"/workspaces/{wid}/database-connections/{restricted_id}/access/grants",
        json={"user_id": member_user_id},
        headers=owner_headers,
    )
    assert grant.status_code == 201, grant.text

    listing = client.get(f"/workspaces/{wid}/dashboards", headers=member_headers)
    item_ids = [item["saved_report_id"] for item in listing.json()[0]["items"]]

    assert item_ids == [open_report, secret_report]
