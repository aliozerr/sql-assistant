from __future__ import annotations

from collections.abc import Generator
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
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


def _register_verified(client: TestClient, email: str) -> dict[str, str]:
    """Register + verify a user and return its authorization headers."""

    register = client.post(
        "/auth/register", json={"email": email, "password": "Correct-password1!"}
    )
    assert register.status_code == 201, register.text
    code = register.json()["email_verification_code"]
    verify = client.post("/auth/verify-email", json={"email": email, "code": code})
    return {"Authorization": f"Bearer {verify.json()['access_token']}"}


def _add_member(session: Session, workspace_id: str, email: str) -> None:
    """Attach an existing user to a workspace as a plain member."""

    user = session.query(User).filter_by(email=email).one()
    session.add(
        WorkspaceMember(
            workspace_id=UUID(workspace_id),
            user_id=user.id,
            role=WorkspaceRole.MEMBER,
        )
    )
    session.commit()


def _policy_environment(
    client: TestClient, session: Session, tmp_path: Path
) -> tuple[dict[str, str], dict[str, str], dict[str, object], dict[str, object]]:
    """Owner + member workspace over a real sqlite target with a deny_column rule.

    Uses a real sqlite file so schema discovery, the real policy evaluator, and
    read-only execution all run for the saved-report path; only auth/email are
    exercised through the public API.
    """

    owner = _register_verified(client, "owner@example.com")
    member_headers = _register_verified(client, "member@example.com")

    target = tmp_path / "hr.sqlite"
    engine = create_engine(f"sqlite:///{target}")
    with engine.begin() as raw:
        raw.execute(
            text("CREATE TABLE employees (id INTEGER PRIMARY KEY, name TEXT, salary INTEGER)")
        )
        raw.execute(text("INSERT INTO employees (name, salary) VALUES ('Ada', 100)"))
    engine.dispose()

    workspace = client.post("/workspaces", json={"name": "HR"}, headers=owner).json()
    connection = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={"name": "hr", "provider_type": "sqlite", "database_name": str(target)},
        headers=owner,
    ).json()
    _add_member(session, workspace["id"], "member@example.com")
    return owner, member_headers, workspace, connection


def _deny_salary_column(
    client: TestClient, owner: dict[str, str], workspace_id: str, connection_id: str
) -> None:
    """Attach a deny_column rule on employees.salary via the management API."""

    rule = client.post(
        f"/workspaces/{workspace_id}/database-connections/{connection_id}/policy-rules",
        json={"rule_type": "deny_column", "table_name": "employees", "column_name": "salary"},
        headers=owner,
    )
    assert rule.status_code == 201, rule.text


def test_saved_report_create_enforces_data_access_policy(
    client: TestClient, session: Session, tmp_path: Path
) -> None:
    owner, member, workspace, connection = _policy_environment(client, session, tmp_path)
    _deny_salary_column(client, owner, workspace["id"], connection["id"])

    denied_payload = {
        "name": "Salaries",
        "question": "What are the salaries?",
        "database_connection_id": connection["id"],
        "generated_sql": "SELECT salary FROM employees",
        "sql_hash": None,
        "visualization": None,
    }
    denied = client.post(
        f"/workspaces/{workspace['id']}/saved-reports", json=denied_payload, headers=member
    )
    assert denied.status_code == 400, denied.text
    assert "salary" in denied.json()["detail"].lower()
    # Nothing was persisted for the denied member request.
    assert client.get(
        f"/workspaces/{workspace['id']}/saved-reports", headers=owner
    ).json() == []

    # An owner bypasses the policy and may save the same SQL.
    allowed = client.post(
        f"/workspaces/{workspace['id']}/saved-reports", json=denied_payload, headers=owner
    )
    assert allowed.status_code == 201, allowed.text


def test_saved_report_run_enforces_policy_added_after_creation(
    client: TestClient, session: Session, tmp_path: Path
) -> None:
    owner, member, workspace, connection = _policy_environment(client, session, tmp_path)

    # The report is saved BEFORE any rule exists, so creation succeeds.
    created = client.post(
        f"/workspaces/{workspace['id']}/saved-reports",
        json={
            "name": "Salaries",
            "question": "What are the salaries?",
            "database_connection_id": connection["id"],
            "generated_sql": "SELECT salary FROM employees",
            "sql_hash": None,
            "visualization": None,
        },
        headers=owner,
    )
    assert created.status_code == 201, created.text
    report_id = created.json()["id"]

    # The connection LATER gains a deny rule for the column the report reads.
    _deny_salary_column(client, owner, workspace["id"], connection["id"])

    member_run = client.post(
        f"/workspaces/{workspace['id']}/saved-reports/{report_id}/run", headers=member
    )
    assert member_run.status_code == 400, member_run.text
    assert "salary" in member_run.json()["detail"].lower()

    # The owner bypasses the policy and still gets fresh results.
    owner_run = client.post(
        f"/workspaces/{workspace['id']}/saved-reports/{report_id}/run", headers=owner
    )
    assert owner_run.status_code == 200, owner_run.text
    assert owner_run.json()["columns"] == ["salary"]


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
