from __future__ import annotations

import sqlite3
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import (
    SQLiteDatabasePathError,
    create_database_connection,
    resolve_sqlite_database_path,
    update_database_connection,
)
from sql_assistant.platform.metadata.database_connection_test_service import build_sqlalchemy_url
from sql_assistant.platform.metadata.database_metadata_service import discover_database_schema
from sql_assistant.platform.models import DatabaseConnection, DatabaseProviderType, Workspace
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def workspace(session: Session) -> Workspace:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    return create_workspace(session, owner=user, name="Ada Analytics")


def _confined_settings(data_directory: Path) -> Settings:
    return Settings(fernet_key="test-fernet-key", sqlite_data_directory=str(data_directory))


def _production_settings(**overrides: object) -> Settings:
    return Settings(
        app_env="production",
        jwt_secret_key="j" * 32,
        fernet_key="f" * 32,
        reload=False,
        enable_docs=False,
        frontend_base_url="https://app.example.test",
        cors_allowed_origins=["https://app.example.test"],
        cors_allowed_origin_regex=None,
        database_url="postgresql+psycopg://sql:secret@db.example.test/platform",
        **overrides,
    )


def test_memory_database_is_always_allowed(tmp_path: Path) -> None:
    for settings in (
        Settings(fernet_key="test-fernet-key"),
        _confined_settings(tmp_path / "data"),
        _production_settings(),
    ):
        assert resolve_sqlite_database_path(":memory:", settings) == ":memory:"
        assert resolve_sqlite_database_path("", settings) == ""


def test_local_environment_without_a_data_directory_is_unchanged(tmp_path: Path) -> None:
    """Local/test envs keep today's behavior so the suite and dev flow are unaffected."""

    settings = Settings(fernet_key="test-fernet-key")

    assert resolve_sqlite_database_path("northwind.db", settings) == "northwind.db"
    assert resolve_sqlite_database_path(str(tmp_path / "x.db"), settings) == str(tmp_path / "x.db")


def test_non_local_environment_without_a_data_directory_fails_closed() -> None:
    settings = _production_settings()

    with pytest.raises(SQLiteDatabasePathError, match="SQLITE_DATA_DIRECTORY"):
        resolve_sqlite_database_path("/etc/passwd", settings)


def test_absolute_path_outside_the_data_directory_is_rejected(tmp_path: Path) -> None:
    data_directory = tmp_path / "data"
    data_directory.mkdir()
    settings = _confined_settings(data_directory)

    with pytest.raises(SQLiteDatabasePathError, match="stay inside"):
        resolve_sqlite_database_path("/etc/passwd", settings)


def test_path_inside_the_data_directory_is_allowed(tmp_path: Path) -> None:
    data_directory = tmp_path / "data"
    data_directory.mkdir()
    settings = _confined_settings(data_directory)

    resolved = resolve_sqlite_database_path(str(data_directory / "tenant.db"), settings)

    assert resolved == str((data_directory / "tenant.db").resolve())


def test_relative_path_resolves_inside_the_data_directory(tmp_path: Path) -> None:
    data_directory = tmp_path / "data"
    data_directory.mkdir()
    settings = _confined_settings(data_directory)

    resolved = resolve_sqlite_database_path("tenant.db", settings)

    assert resolved == str((data_directory / "tenant.db").resolve())


def test_parent_traversal_out_of_the_data_directory_is_rejected(tmp_path: Path) -> None:
    data_directory = tmp_path / "data"
    data_directory.mkdir()
    (tmp_path / "other.db").write_text("x", encoding="utf-8")
    settings = _confined_settings(data_directory)

    with pytest.raises(SQLiteDatabasePathError, match="stay inside"):
        resolve_sqlite_database_path("../other.db", settings)


def test_symlink_out_of_the_data_directory_is_rejected(tmp_path: Path) -> None:
    data_directory = tmp_path / "data"
    data_directory.mkdir()
    outside = tmp_path / "outside.db"
    outside.write_text("x", encoding="utf-8")
    (data_directory / "escape.db").symlink_to(outside)
    settings = _confined_settings(data_directory)

    with pytest.raises(SQLiteDatabasePathError, match="stay inside"):
        resolve_sqlite_database_path(str(data_directory / "escape.db"), settings)


def test_sqlite_uri_filename_is_rejected(tmp_path: Path) -> None:
    settings = _confined_settings(tmp_path)

    with pytest.raises(SQLiteDatabasePathError, match="URI"):
        resolve_sqlite_database_path("file:/etc/passwd?mode=ro", settings)


def test_create_rejects_a_sqlite_path_outside_the_data_directory(
    session: Session,
    workspace: Workspace,
    tmp_path: Path,
) -> None:
    data_directory = tmp_path / "data"
    data_directory.mkdir()
    settings = _confined_settings(data_directory)

    with pytest.raises(SQLiteDatabasePathError):
        create_database_connection(
            session,
            workspace=workspace,
            settings=settings,
            name="Host files",
            provider_type=DatabaseProviderType.SQLITE,
            database_name="/etc/passwd",
        )


def test_update_rejects_a_sqlite_path_outside_the_data_directory(
    session: Session,
    workspace: Workspace,
    tmp_path: Path,
) -> None:
    data_directory = tmp_path / "data"
    data_directory.mkdir()
    settings = _confined_settings(data_directory)
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Tenant",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="tenant.db",
    )

    with pytest.raises(SQLiteDatabasePathError):
        update_database_connection(
            session,
            connection=connection,
            workspace=workspace,
            settings=settings,
            name="Tenant",
            provider_type=DatabaseProviderType.SQLITE,
            database_name="/etc/passwd",
        )


def test_preexisting_row_cannot_bypass_confinement_at_engine_build(
    session: Session,
    workspace: Workspace,
    tmp_path: Path,
) -> None:
    """A row written before the data directory existed is still confined."""

    data_directory = tmp_path / "data"
    data_directory.mkdir()
    connection = DatabaseConnection(
        workspace=workspace,
        name="Legacy",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="/etc/passwd",
        connection_options_json={},
    )
    session.add(connection)
    session.flush()

    with pytest.raises(SQLiteDatabasePathError, match="stay inside"):
        build_sqlalchemy_url(connection, _confined_settings(data_directory))


def test_discovery_cannot_read_a_real_database_outside_the_data_directory(
    session: Session,
    workspace: Workspace,
    tmp_path: Path,
) -> None:
    """End-to-end: a real, readable SQLite file outside the root stays unreadable."""

    data_directory = tmp_path / "data"
    data_directory.mkdir()
    other_tenant_db = tmp_path / "other_tenant.db"
    with sqlite3.connect(other_tenant_db) as raw_connection:
        raw_connection.execute("CREATE TABLE salaries (person TEXT, amount INTEGER)")
        raw_connection.execute("INSERT INTO salaries VALUES ('ada', 100)")

    connection = DatabaseConnection(
        workspace=workspace,
        name="Other tenant",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(other_tenant_db),
        connection_options_json={},
    )
    session.add(connection)
    session.flush()

    unconfined = Settings(fernet_key="test-fernet-key")
    unconfined_schema = discover_database_schema(connection, unconfined)
    assert any(table.name == "salaries" for table in unconfined_schema.tables)

    with pytest.raises(SQLiteDatabasePathError):
        discover_database_schema(connection, _confined_settings(data_directory))
