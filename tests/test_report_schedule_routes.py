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


def _saved_report(client: TestClient, headers: dict[str, str], workspace_id: str) -> str:
    connection = client.post(
        f"/workspaces/{workspace_id}/database-connections",
        json={"name": "db", "provider_type": "sqlite", "database_name": ":memory:"},
        headers=headers,
    ).json()
    report = client.post(
        f"/workspaces/{workspace_id}/saved-reports",
        json={
            "name": "One",
            "question": "What is one?",
            "database_connection_id": connection["id"],
            "generated_sql": "SELECT 1 AS n",
        },
        headers=headers,
    )
    assert report.status_code == 201, report.text
    return str(report.json()["id"])


def test_report_schedule_create_list_patch_delete(client: TestClient) -> None:
    headers = _auth(client)
    workspace = client.post("/workspaces", json={"name": "Reports Co"}, headers=headers).json()
    report_id = _saved_report(client, headers, workspace["id"])

    created = client.post(
        f"/workspaces/{workspace['id']}/report-schedules",
        json={
            "saved_report_id": report_id,
            "frequency": "weekly",
            "hour_utc": 9,
            "day_of_week": 0,
            "recipients": ["a@example.com"],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    schedule_id = created.json()["id"]
    assert created.json()["next_run_at"] is not None
    assert created.json()["is_active"] is True

    # Weekly schedules require a day of week -> business-rule validation error.
    invalid = client.post(
        f"/workspaces/{workspace['id']}/report-schedules",
        json={
            "saved_report_id": report_id,
            "frequency": "weekly",
            "hour_utc": 9,
            "recipients": ["a@example.com"],
        },
        headers=headers,
    )
    assert invalid.status_code == 422, invalid.text

    listing = client.get(f"/workspaces/{workspace['id']}/report-schedules", headers=headers)
    assert listing.status_code == 200
    assert [schedule["id"] for schedule in listing.json()] == [schedule_id]

    paused = client.patch(
        f"/workspaces/{workspace['id']}/report-schedules/{schedule_id}",
        json={"is_active": False},
        headers=headers,
    )
    assert paused.status_code == 200, paused.text
    assert paused.json()["is_active"] is False

    deleted = client.delete(
        f"/workspaces/{workspace['id']}/report-schedules/{schedule_id}", headers=headers
    )
    assert deleted.status_code == 204
