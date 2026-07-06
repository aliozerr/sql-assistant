from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.metadata.database_connection_test_service import (
    build_sqlalchemy_url,
    check_database_connection,
)
from sql_assistant.platform.models import DatabaseConnection, DatabaseProviderType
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


def test_build_sqlalchemy_url_creates_postgresql_url(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Production Postgres",
        provider_type=DatabaseProviderType.POSTGRESQL,
        database_name="analytics",
        host="db.example.com",
        port=5432,
        username="analytics_user",
        password="db-secret",
    )

    url = build_sqlalchemy_url(connection, settings)

    assert url.drivername == "postgresql+psycopg"
    assert url.username == "analytics_user"
    assert url.password == "db-secret"
    assert url.host == "db.example.com"
    assert url.port == 5432
    assert url.database == "analytics"


def test_build_sqlalchemy_url_creates_mysql_url(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Reporting MySQL",
        provider_type=DatabaseProviderType.MYSQL,
        database_name="reporting",
        host="mysql.example.com",
        port=3306,
        username="report_user",
        password="mysql-secret",
    )

    url = build_sqlalchemy_url(connection, settings)

    assert url.drivername == "mysql+pymysql"
    assert url.username == "report_user"
    assert url.password == "mysql-secret"
    assert url.host == "mysql.example.com"
    assert url.port == 3306
    assert url.database == "reporting"


def test_test_database_connection_succeeds_for_sqlite_memory_database(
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
        database_name=":memory:",
    )

    result = check_database_connection(connection, settings)

    assert result.is_successful is True
    assert result.message == "Database connection succeeded."


def test_test_database_connection_returns_failure_for_unsupported_provider(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    # MSSQL can no longer be created through the service (it is rejected), so
    # build the model directly to assert the URL builder still fails closed for
    # a legacy/unsupported provider row.
    connection = DatabaseConnection(
        workspace=workspace,
        name="Reporting MSSQL",
        provider_type=DatabaseProviderType.MSSQL,
        database_name="reporting",
    )
    session.add(connection)
    session.flush()

    result = check_database_connection(connection, settings)

    assert result.is_successful is False
    assert result.message == "Unsupported database provider: mssql"


def test_test_database_connection_returns_failure_for_invalid_stored_password(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Production Postgres",
        provider_type=DatabaseProviderType.POSTGRESQL,
        database_name="analytics",
        host="db.example.com",
        port=5432,
        username="analytics_user",
        password="db-secret",
    )
    connection.encrypted_password = "not-a-fernet-token"

    result = check_database_connection(connection, settings)

    assert result.is_successful is False
    assert result.message == "Stored database password could not be decrypted."
