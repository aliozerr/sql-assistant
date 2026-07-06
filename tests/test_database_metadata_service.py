from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.metadata.database_metadata_service import (
    discover_database_routines,
    discover_database_schema,
    try_discover_database_routines,
    try_discover_database_schema,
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


def test_discover_database_schema_returns_tables_columns_and_keys(
    tmp_path: Path,
    session: Session,
    settings: Settings,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("PRAGMA foreign_keys = ON"))
        connection.execute(
            text(
                """
                CREATE TABLE customers (
                    id INTEGER PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE
                )
                """
            )
        )
        connection.execute(
            text(
                """
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY,
                    customer_id INTEGER NOT NULL,
                    total NUMERIC NOT NULL DEFAULT 0,
                    FOREIGN KEY(customer_id) REFERENCES customers(id)
                )
                """
            )
        )
        connection.execute(text("CREATE INDEX ix_orders_customer_id ON orders(customer_id)"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )

    schema = discover_database_schema(database_connection, settings)

    tables_by_name = {table.name: table for table in schema.tables}
    assert set(tables_by_name) == {"customers", "orders"}

    customers = tables_by_name["customers"]
    assert customers.primary_key_columns == ["id"]
    assert [column.name for column in customers.columns] == ["id", "email"]
    assert customers.columns[1].is_nullable is False

    orders = tables_by_name["orders"]
    assert orders.primary_key_columns == ["id"]
    assert [column.name for column in orders.columns] == ["id", "customer_id", "total"]
    assert orders.foreign_keys[0].constrained_columns == ["customer_id"]
    assert orders.foreign_keys[0].referred_table == "customers"
    assert orders.foreign_keys[0].referred_columns == ["id"]
    assert orders.indexes[0].name == "ix_orders_customer_id"
    assert orders.indexes[0].column_names == ["customer_id"]


def test_discover_samples_low_cardinality_column_values(
    tmp_path: Path,
    session: Session,
    settings: Settings,
) -> None:
    target_database_path = tmp_path / "sampled.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE products (
                    id INTEGER PRIMARY KEY,
                    sku TEXT UNIQUE,
                    status TEXT,
                    discontinued INTEGER,
                    name TEXT,
                    api_token TEXT
                )
                """
            )
        )
        for index in range(40):
            connection.execute(
                text(
                    "INSERT INTO products (sku, status, discontinued, name, api_token) "
                    "VALUES (:sku, :status, :disc, :name, :tok)"
                ),
                {
                    "sku": f"SKU-{index}",
                    "status": "active" if index % 2 == 0 else "archived",
                    "disc": index % 2,
                    "name": f"Product number {index}",
                    "tok": "tok-a" if index % 2 == 0 else "tok-b",
                },
            )

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Sampled SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )

    schema = discover_database_schema(database_connection, settings)
    columns = {column.name: column for column in schema.tables[0].columns}

    # Low-cardinality categorical/flag columns get their real domain...
    assert set(columns["status"].sample_values) == {"active", "archived"}
    assert set(columns["discontinued"].sample_values) == {"0", "1"}
    # ...while ids (PK), unique columns, and high-cardinality text are skipped.
    assert columns["id"].sample_values == []
    assert columns["sku"].sample_values == []
    assert columns["name"].sample_values == []
    # ...and a sensitively-named column is skipped even though it is low-cardinality.
    assert columns["api_token"].sample_values == []


def test_value_sampling_can_be_disabled_by_settings(
    tmp_path: Path,
    session: Session,
) -> None:
    target_database_path = tmp_path / "nosample.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE t (id INTEGER PRIMARY KEY, status TEXT)"))
        connection.execute(text("INSERT INTO t (status) VALUES ('a'), ('b'), ('a')"))

    settings = Settings(fernet_key="test-fernet-key", schema_value_sampling_enabled=False)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="No-sample SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )

    schema = discover_database_schema(database_connection, settings)
    columns = {column.name: column for column in schema.tables[0].columns}
    assert columns["status"].sample_values == []


def test_try_discover_database_schema_returns_failure_for_unsupported_provider(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    # MSSQL is rejected by the connection service now, so build the model
    # directly to assert discovery still fails closed for an unsupported row.
    database_connection = DatabaseConnection(
        workspace=workspace,
        name="Reporting MSSQL",
        provider_type=DatabaseProviderType.MSSQL,
        database_name="reporting",
    )
    session.add(database_connection)
    session.flush()

    schema, error_message = try_discover_database_schema(database_connection, settings)

    assert schema is None
    assert error_message == "Database schema discovery failed: ValueError"


def test_discover_database_routines_returns_empty_list_for_sqlite(
    tmp_path: Path,
    session: Session,
    settings: Settings,
) -> None:
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE customers (id INTEGER PRIMARY KEY)"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )

    routines = discover_database_routines(database_connection, settings)

    assert routines.routines == []


def test_try_discover_database_routines_returns_failure_for_unsupported_provider(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    # MSSQL is rejected by the connection service now, so build the model
    # directly to assert discovery still fails closed for an unsupported row.
    database_connection = DatabaseConnection(
        workspace=workspace,
        name="Reporting MSSQL",
        provider_type=DatabaseProviderType.MSSQL,
        database_name="reporting",
    )
    session.add(database_connection)
    session.flush()

    routines, error_message = try_discover_database_routines(database_connection, settings)

    assert routines is None
    assert error_message == "Database routine discovery failed: ValueError"
