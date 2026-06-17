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
    client.post("/auth/register", json={"email": "r@example.com", "password": "Correct-password1!"})
    register = client.post(
        "/auth/register", json={"email": "owner@example.com", "password": "Correct-password1!"}
    )
    code = register.json()["email_verification_code"]
    verify = client.post(
        "/auth/verify-email", json={"email": "owner@example.com", "code": code}
    )
    return {"Authorization": f"Bearer {verify.json()['access_token']}"}


def test_saved_report_create_run_list_delete(client: TestClient) -> None:
    headers = _auth(client)
    workspace = client.post("/workspaces", json={"name": "Reports Co"}, headers=headers).json()
    connection = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={"name": "db", "provider_type": "sqlite", "database_name": ":memory:"},
        headers=headers,
    ).json()

    created = client.post(
        f"/workspaces/{workspace['id']}/saved-reports",
        json={
            "name": "One",
            "question": "What is one?",
            "database_connection_id": connection["id"],
            "generated_sql": "SELECT 1 AS n",
            "sql_hash": "abc",
            "visualization": {"chart_type": "metric"},
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    report_id = created.json()["id"]

    listing = client.get(f"/workspaces/{workspace['id']}/saved-reports", headers=headers)
    assert listing.status_code == 200
    assert [report["id"] for report in listing.json()] == [report_id]

    run = client.post(
        f"/workspaces/{workspace['id']}/saved-reports/{report_id}/run", headers=headers
    )
    assert run.status_code == 200, run.text
    assert run.json()["columns"] == ["n"]
    assert run.json()["rows"][0]["n"] == 1

    deleted = client.delete(
        f"/workspaces/{workspace['id']}/saved-reports/{report_id}", headers=headers
    )
    assert deleted.status_code == 204
