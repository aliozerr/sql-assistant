from __future__ import annotations

from collections.abc import Generator
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session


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


def _auth(client: TestClient) -> dict[str, str]:
    register = client.post(
        "/auth/register", json={"email": "owner@example.com", "password": "Correct-password1!"}
    )
    code = register.json()["email_verification_code"]
    verify = client.post("/auth/verify-email", json={"email": "owner@example.com", "code": code})
    return {"Authorization": f"Bearer {verify.json()['access_token']}"}


def _saved_report(client: TestClient, headers: dict[str, str], workspace_id: str, name: str) -> str:
    connection = client.post(
        f"/workspaces/{workspace_id}/database-connections",
        json={"name": f"db-{name}", "provider_type": "sqlite", "database_name": ":memory:"},
        headers=headers,
    ).json()
    report = client.post(
        f"/workspaces/{workspace_id}/saved-reports",
        json={
            "name": name,
            "question": "What is one?",
            "database_connection_id": connection["id"],
            "generated_sql": "SELECT 1 AS n",
        },
        headers=headers,
    )
    assert report.status_code == 201, report.text
    return str(report.json()["id"])


def test_dashboard_create_list_patch_delete(client: TestClient) -> None:
    headers = _auth(client)
    workspace = client.post("/workspaces", json={"name": "Dash Co"}, headers=headers).json()
    wid = workspace["id"]
    first = _saved_report(client, headers, wid, "A")
    second = _saved_report(client, headers, wid, "B")

    created = client.post(
        f"/workspaces/{wid}/dashboards",
        json={"name": "Overview", "saved_report_ids": [second, first]},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    dashboard_id = created.json()["id"]
    # Membership keeps the submitted order.
    assert [item["saved_report_id"] for item in created.json()["items"]] == [second, first]

    listing = client.get(f"/workspaces/{wid}/dashboards", headers=headers)
    assert listing.status_code == 200
    assert [d["id"] for d in listing.json()] == [dashboard_id]

    patched = client.patch(
        f"/workspaces/{wid}/dashboards/{dashboard_id}",
        json={"name": "Renamed", "saved_report_ids": [first]},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Renamed"
    assert [item["saved_report_id"] for item in patched.json()["items"]] == [first]

    deleted = client.delete(f"/workspaces/{wid}/dashboards/{dashboard_id}", headers=headers)
    assert deleted.status_code == 204


def test_dashboard_rejects_foreign_report(client: TestClient) -> None:
    headers = _auth(client)
    workspace = client.post("/workspaces", json={"name": "Dash Co"}, headers=headers).json()

    response = client.post(
        f"/workspaces/{workspace['id']}/dashboards",
        json={"name": "Bad", "saved_report_ids": [str(uuid4())]},
        headers=headers,
    )
    assert response.status_code == 422, response.text


def test_dashboard_duplicate_name_conflict(client: TestClient) -> None:
    headers = _auth(client)
    workspace = client.post("/workspaces", json={"name": "Dash Co"}, headers=headers).json()
    wid = workspace["id"]
    client.post(f"/workspaces/{wid}/dashboards", json={"name": "Same"}, headers=headers)

    duplicate = client.post(
        f"/workspaces/{wid}/dashboards", json={"name": "Same"}, headers=headers
    )
    assert duplicate.status_code == 409, duplicate.text
