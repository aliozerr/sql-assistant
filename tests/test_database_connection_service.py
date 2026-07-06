from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import (
    DuplicateDatabaseConnectionNameError,
    create_database_connection,
    decrypt_database_password,
    get_database_connection_by_name,
    list_database_connections,
    normalize_database_connection_name,
)
from sql_assistant.platform.models import DatabaseProviderType
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(fernet_key="test-fernet-key")


def test_normalize_database_connection_name_strips_and_collapses_whitespace() -> None:
    assert normalize_database_connection_name("  Production    DB ") == "Production DB"


def test_create_database_connection_encrypts_password(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name=" Production Postgres ",
        provider_type=DatabaseProviderType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="analytics",
        username="analytics_user",
        password="db-secret",
        ssl_mode="require",
        connection_options={"statement_timeout": 30},
    )

    assert connection.name == "Production Postgres"
    assert connection.provider_type == DatabaseProviderType.POSTGRESQL
    assert connection.host == "localhost"
    assert connection.port == 5432
    assert connection.database_name == "analytics"
    assert connection.username == "analytics_user"
    assert connection.encrypted_password != "db-secret"
    assert connection.ssl_mode == "require"
    assert connection.connection_options_json == {"statement_timeout": 30}
    assert decrypt_database_password(connection, settings) == "db-secret"


def test_create_database_connection_allows_missing_password(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Local SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="local.db",
    )

    assert connection.encrypted_password is None
    assert decrypt_database_password(connection, settings) is None


def test_create_database_connection_rejects_duplicate_name(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Production DB",
        provider_type=DatabaseProviderType.POSTGRESQL,
        database_name="analytics",
    )

    with pytest.raises(DuplicateDatabaseConnectionNameError):
        create_database_connection(
            session,
            workspace=workspace,
            settings=settings,
            name=" Production   DB ",
            provider_type=DatabaseProviderType.POSTGRESQL,
            database_name="analytics_replica",
        )


def test_get_database_connection_by_name_uses_normalized_lookup(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Production DB",
        provider_type=DatabaseProviderType.POSTGRESQL,
        database_name="analytics",
    )

    found_connection = get_database_connection_by_name(
        session,
        workspace,
        " Production   DB ",
    )

    assert found_connection == connection


def test_list_database_connections_returns_active_workspace_connections(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=other_user, name="Grace Analytics")
    first_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Production DB",
        provider_type=DatabaseProviderType.POSTGRESQL,
        database_name="analytics",
    )
    inactive_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Archive DB",
        provider_type=DatabaseProviderType.MYSQL,
        database_name="archive",
    )
    inactive_connection.is_active = False
    create_database_connection(
        session,
        workspace=other_workspace,
        settings=settings,
        name="Other DB",
        provider_type=DatabaseProviderType.POSTGRESQL,
        database_name="other",
    )

    connections = list_database_connections(session, workspace)

    assert connections == [first_connection]
