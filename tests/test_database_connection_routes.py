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
from sql_assistant.platform.models import (
    AuditLog,
    DatabaseRoutineSnapshot,
    DatabaseSchemaSnapshot,
    User,
    WorkspaceMember,
    WorkspaceRole,
)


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
    """Register a user and return its access token."""

    response = client.post(
        "/auth/register",
        json={"email": email, "password": "Correct-password1!"},
    )
    return str(response.json()["access_token"])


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


def test_create_database_connection_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/workspaces/00000000-0000-0000-0000-000000000000/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
            "password": "first-secret",
        },
    )

    assert response.status_code == 401


def test_create_database_connection_returns_secretless_response(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": " Production   Postgres ",
            "provider_type": "postgresql",
            "database_name": "analytics",
            "host": "localhost",
            "port": 5432,
            "username": "analytics_user",
            "password": "db-secret",
            "ssl_mode": "require",
            "connection_options": {"statement_timeout": 30},
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 201
    body = response.json()
    assert body["workspace_id"] == workspace["id"]
    assert body["name"] == "Production Postgres"
    assert body["provider_type"] == "postgresql"
    assert body["database_name"] == "analytics"
    assert body["host"] == "localhost"
    assert body["port"] == 5432
    assert body["username"] == "analytics_user"
    assert body["ssl_mode"] == "require"
    assert body["connection_options"] == {"statement_timeout": 30}
    assert "password" not in body
    assert "encrypted_password" not in body
    audit_log = session.query(AuditLog).filter_by(event_type="database_connection.created").one()
    assert audit_log.metadata_json == {
        "database_connection_id": body["id"],
        "provider_type": "postgresql",
    }


def test_create_database_connection_rejects_duplicate_name(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    payload = {
        "name": "Production DB",
        "provider_type": "postgresql",
        "database_name": "analytics",
    }

    first_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json=payload,
        headers=auth_headers(token),
    )
    duplicate_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={**payload, "name": " Production   DB "},
        headers=auth_headers(token),
    )

    assert first_response.status_code == 201
    assert duplicate_response.status_code == 409


def test_create_database_connection_rejects_blank_password(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
            "password": "",
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 422


def test_update_database_connection_keeps_password_when_password_is_null(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
            "host": "localhost",
            "port": 5432,
            "username": "analytics_user",
            "password": "db-secret",
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.patch(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}",
        json={
            "name": " Reporting   DB ",
            "provider_type": "postgresql",
            "database_name": "reporting",
            "host": "db.internal",
            "port": 5433,
            "username": "reporting_user",
            "password": None,
            "ssl_mode": "require",
            "connection_options": {"application_name": "sql-assistant"},
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == database_connection_id
    assert body["name"] == "Reporting DB"
    assert body["database_name"] == "reporting"
    assert body["host"] == "db.internal"
    assert body["port"] == 5433
    assert body["username"] == "reporting_user"
    assert body["ssl_mode"] == "require"
    assert body["connection_options"] == {"application_name": "sql-assistant"}
    assert "password" not in body
    audit_log = session.query(AuditLog).filter_by(event_type="database_connection.updated").one()
    assert audit_log.metadata_json == {
        "database_connection_id": database_connection_id,
        "provider_type": "postgresql",
        "password_updated": False,
        "schema_snapshots_deleted": 0,
        "routine_snapshots_deleted": 0,
    }


def test_update_database_connection_invalidates_schema_snapshots(
    client: TestClient,
    session: Session,
    tmp_path: Path,
) -> None:
    first_database_path = tmp_path / "first.db"
    first_engine = create_engine(f"sqlite:///{first_database_path}")
    with first_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY)"))

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(first_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]
    schema_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        headers=auth_headers(token),
    )

    second_database_path = tmp_path / "second.db"
    second_database_path.touch()
    update_response = client.patch(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(second_database_path),
        },
        headers=auth_headers(token),
    )
    cache_only_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        params={"cache_only": "true"},
        headers=auth_headers(token),
    )

    assert schema_response.status_code == 200
    assert update_response.status_code == 200
    assert cache_only_response.status_code == 404
    assert session.query(DatabaseSchemaSnapshot).count() == 0
    audit_log = session.query(AuditLog).filter_by(event_type="database_connection.updated").one()
    assert audit_log.metadata_json["schema_snapshots_deleted"] == 1
    assert audit_log.metadata_json["routine_snapshots_deleted"] == 0


def test_update_database_connection_invalidates_routine_snapshots(
    client: TestClient,
    session: Session,
    tmp_path: Path,
) -> None:
    first_database_path = tmp_path / "first.db"
    first_database_path.touch()

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(first_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]
    routines_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        headers=auth_headers(token),
    )

    second_database_path = tmp_path / "second.db"
    second_database_path.touch()
    update_response = client.patch(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(second_database_path),
        },
        headers=auth_headers(token),
    )
    cache_only_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        params={"cache_only": "true"},
        headers=auth_headers(token),
    )

    assert routines_response.status_code == 200
    assert update_response.status_code == 200
    assert cache_only_response.status_code == 404
    assert session.query(DatabaseRoutineSnapshot).count() == 0
    audit_log = session.query(AuditLog).filter_by(event_type="database_connection.updated").one()
    assert audit_log.metadata_json["schema_snapshots_deleted"] == 0
    assert audit_log.metadata_json["routine_snapshots_deleted"] == 1


def test_update_database_connection_rejects_duplicate_name(client: TestClient) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    first_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
        },
        headers=auth_headers(token),
    )
    client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Archive DB",
            "provider_type": "sqlite",
            "database_name": ":memory:",
        },
        headers=auth_headers(token),
    )

    response = client.patch(
        f"/workspaces/{workspace['id']}/database-connections/{first_response.json()['id']}",
        json={
            "name": " Archive   DB ",
            "provider_type": "postgresql",
            "database_name": "analytics",
            "password": None,
        },
        headers=auth_headers(token),
    )

    assert response.status_code == 409


def test_list_database_connections_returns_workspace_connections(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    first_workspace = create_workspace(client, first_token, "Ada Analytics")
    second_workspace = create_workspace(client, second_token, "Grace Analytics")
    client.post(
        f"/workspaces/{first_workspace['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
        },
        headers=auth_headers(first_token),
    )
    client.post(
        f"/workspaces/{second_workspace['id']}/database-connections",
        json={
            "name": "Archive DB",
            "provider_type": "mysql",
            "database_name": "archive",
        },
        headers=auth_headers(second_token),
    )

    response = client.get(
        f"/workspaces/{first_workspace['id']}/database-connections",
        headers=auth_headers(first_token),
    )

    assert response.status_code == 200
    assert [connection["name"] for connection in response.json()] == ["Production DB"]
    assert response.json()[0]["database_name"] == "analytics"
    assert "host" in response.json()[0]
    assert "connection_options" in response.json()[0]
    assert "password" not in response.json()[0]
    assert "encrypted_password" not in response.json()[0]


def test_list_database_connections_allows_workspace_member(
    client: TestClient,
    session: Session,
) -> None:
    owner_token = register_and_get_token(client, "ada@example.com")
    member_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, owner_token, "Ada Analytics")
    client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
        },
        headers=auth_headers(owner_token),
    )
    add_workspace_member(
        session,
        workspace_id=workspace["id"],
        user_email="grace@example.com",
    )

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(member_token),
    )

    assert response.status_code == 200
    assert [connection["name"] for connection in response.json()] == ["Production DB"]
    assert set(response.json()[0]) == {"id", "name", "provider_type", "is_active"}


def test_create_database_connection_rejects_workspace_member(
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
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
        },
        headers=auth_headers(member_token),
    )

    assert response.status_code == 403


def test_create_database_connection_rejects_workspace_non_member(client: TestClient) -> None:
    first_token = register_and_get_token(client, "ada@example.com")
    second_token = register_and_get_token(client, "grace@example.com")
    workspace = create_workspace(client, first_token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Production DB",
            "provider_type": "postgresql",
            "database_name": "analytics",
        },
        headers=auth_headers(second_token),
    )

    assert response.status_code == 403


def test_test_database_connection_returns_result_and_audit_log(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Local SQLite",
            "provider_type": "sqlite",
            "database_name": ":memory:",
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.post(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/test",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json() == {
        "is_successful": True,
        "message": "Database connection succeeded.",
    }
    audit_log = session.query(AuditLog).filter_by(event_type="database_connection.tested").one()
    assert audit_log.metadata_json == {
        "database_connection_id": database_connection_id,
        "is_successful": True,
    }


def test_test_database_connection_returns_404_for_missing_connection(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.post(
        f"/workspaces/{workspace['id']}/database-connections/"
        "00000000-0000-0000-0000-000000000000/test",
        headers=auth_headers(token),
    )

    assert response.status_code == 404


def test_delete_database_connection_removes_connection_and_logs_audit(
    client: TestClient,
    session: Session,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Local SQLite",
            "provider_type": "sqlite",
            "database_name": ":memory:",
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.delete(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}",
        headers=auth_headers(token),
    )
    list_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections",
        headers=auth_headers(token),
    )

    assert response.status_code == 204
    assert list_response.json() == []
    audit_log = session.query(AuditLog).filter_by(event_type="database_connection.deleted").one()
    assert audit_log.metadata_json == {
        "database_connection_id": database_connection_id,
        "provider_type": "sqlite",
    }


def test_delete_database_connection_returns_404_for_missing_connection(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.delete(
        f"/workspaces/{workspace['id']}/database-connections/00000000-0000-0000-0000-000000000000",
        headers=auth_headers(token),
    )

    assert response.status_code == 404


def test_discover_database_schema_returns_table_metadata(
    client: TestClient,
    session: Session,
    tmp_path: Path,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY, email TEXT)"))

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(target_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    assert response.json()["tables"][0]["name"] == "customers"
    assert [column["name"] for column in response.json()["tables"][0]["columns"]] == [
        "id",
        "email",
    ]
    audit_log = (
        session.query(AuditLog).filter_by(event_type="database_connection.schema_discovered").one()
    )
    schema_snapshot = session.query(DatabaseSchemaSnapshot).one()
    assert audit_log.metadata_json == {
        "database_connection_id": database_connection_id,
        "schema_snapshot_id": str(schema_snapshot.id),
        "schema_hash": schema_snapshot.schema_hash,
        "table_count": 1,
    }
    assert schema_snapshot.table_count == 1
    tables = schema_snapshot.schema_json["tables"]
    assert isinstance(tables, list)
    first_table = tables[0]
    assert isinstance(first_table, dict)
    assert first_table["name"] == "customers"


def test_discover_database_schema_returns_cached_snapshot_without_refresh(
    client: TestClient,
    session: Session,
    tmp_path: Path,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY, email TEXT)"))

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(target_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    first_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        headers=auth_headers(token),
    )
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY)"))
    second_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        headers=auth_headers(token),
    )
    refresh_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        params={"refresh": "true"},
        headers=auth_headers(token),
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert refresh_response.status_code == 200
    assert [table["name"] for table in second_response.json()["tables"]] == ["customers"]
    assert [table["name"] for table in refresh_response.json()["tables"]] == [
        "customers",
        "orders",
    ]
    assert session.query(DatabaseSchemaSnapshot).count() == 2


def test_discover_database_schema_cache_only_returns_404_without_snapshot(
    client: TestClient,
    tmp_path: Path,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY, email TEXT)"))

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(target_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        params={"cache_only": "true"},
        headers=auth_headers(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Database schema snapshot was not found."


def test_discover_database_schema_returns_404_for_missing_connection(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/"
        "00000000-0000-0000-0000-000000000000/schema",
        headers=auth_headers(token),
    )

    assert response.status_code == 404


def test_discover_database_schema_returns_400_for_unsupported_provider(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Reporting MSSQL",
            "provider_type": "mssql",
            "database_name": "reporting",
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/schema",
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Database schema discovery failed: ValueError"


def test_discover_database_routines_returns_empty_list_for_sqlite(
    client: TestClient,
    session: Session,
    tmp_path: Path,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY)"))

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(target_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        headers=auth_headers(token),
    )

    assert response.status_code == 200
    audit_log = (
        session.query(AuditLog)
        .filter_by(event_type="database_connection.routines_discovered")
        .one()
    )
    routine_snapshot = session.query(DatabaseRoutineSnapshot).one()
    assert response.json() == {
        "routines": [],
        "snapshot_source": "live",
        "routine_hash": routine_snapshot.routine_hash,
    }
    assert audit_log.metadata_json == {
        "database_connection_id": database_connection_id,
        "routine_snapshot_id": str(routine_snapshot.id),
        "routine_hash": routine_snapshot.routine_hash,
        "routine_count": 0,
    }
    assert routine_snapshot.routine_count == 0
    assert routine_snapshot.routines_json == {"routines": []}


def test_discover_database_routines_returns_cached_snapshot_without_refresh(
    client: TestClient,
    session: Session,
    tmp_path: Path,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY)"))

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(target_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    first_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        headers=auth_headers(token),
    )
    second_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        headers=auth_headers(token),
    )
    refresh_response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        params={"refresh": "true"},
        headers=auth_headers(token),
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert refresh_response.status_code == 200
    assert second_response.json()["routines"] == []
    assert second_response.json()["snapshot_source"] == "snapshot"
    assert session.query(DatabaseRoutineSnapshot).count() == 2


def test_discover_database_routines_cache_only_returns_404_without_snapshot(
    client: TestClient,
    tmp_path: Path,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY)"))

    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Target SQLite",
            "provider_type": "sqlite",
            "database_name": str(target_database_path),
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        params={"cache_only": "true"},
        headers=auth_headers(token),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Database routine snapshot was not found."


def test_discover_database_routines_returns_404_for_missing_connection(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/"
        "00000000-0000-0000-0000-000000000000/routines",
        headers=auth_headers(token),
    )

    assert response.status_code == 404


def test_discover_database_routines_returns_400_for_unsupported_provider(
    client: TestClient,
) -> None:
    token = register_and_get_token(client, "ada@example.com")
    workspace = create_workspace(client, token, "Ada Analytics")
    create_response = client.post(
        f"/workspaces/{workspace['id']}/database-connections",
        json={
            "name": "Reporting MSSQL",
            "provider_type": "mssql",
            "database_name": "reporting",
        },
        headers=auth_headers(token),
    )
    database_connection_id = create_response.json()["id"]

    response = client.get(
        f"/workspaces/{workspace['id']}/database-connections/{database_connection_id}/routines",
        headers=auth_headers(token),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Database routine discovery failed: ValueError"
