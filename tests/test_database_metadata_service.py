from __future__ import annotations

from collections.abc import Generator, Sequence
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.dialects import mysql, postgresql
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

import sql_assistant.platform.metadata.database_metadata_service as metadata_service
from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.metadata.database_metadata_service import (
    discover_database_routines,
    discover_database_schema,
    is_system_schema_name,
    qualified_table_name,
    try_discover_database_routines,
    try_discover_database_schema,
)
from sql_assistant.platform.models import DatabaseConnection, DatabaseProviderType
from sql_assistant.platform.workspace.service import create_workspace

ADVENTUREWORKS_PORT = 5435
ADVENTUREWORKS_DATABASE = "Adventureworks"
ADVENTUREWORKS_SCHEMAS = {"sales", "person", "production", "humanresources", "purchasing"}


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


@pytest.mark.parametrize(
    ("dialect_name", "schema_name", "expected"),
    [
        ("postgresql", "public", False),
        ("postgresql", "sales", False),
        ("postgresql", "pg_catalog", True),
        ("postgresql", "information_schema", True),
        ("postgresql", "pg_toast", True),
        ("postgresql", "pg_toast_temp_1", True),
        ("postgresql", "pg_temp_3", True),
        ("mysql", "shop", False),
        ("mysql", "mysql", True),
        ("mysql", "sys", True),
        ("mysql", "performance_schema", True),
        ("mysql", "information_schema", True),
        ("mssql", "dbo", False),
        ("mssql", "sys", True),
        ("mssql", "INFORMATION_SCHEMA", True),
        ("mssql", "db_owner", True),
        ("mssql", "db_datareader", True),
        # An unrecognized dialect still refuses the SQL standard catalog.
        ("exotic", "information_schema", True),
        ("exotic", "reporting", False),
    ],
)
def test_is_system_schema_name_matches_provider_rules(
    dialect_name: str, schema_name: str, expected: bool
) -> None:
    assert is_system_schema_name(schema_name, dialect_name) is expected


class _FakeResult:
    def __init__(self, rows: list[tuple[object, ...]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[object, ...]]:
        return self._rows


class _FakeConnection:
    def __init__(self, engine: _FakeEngine) -> None:
        self._engine = engine

    def __enter__(self) -> _FakeConnection:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        return None

    def execute(self, clause: Any) -> _FakeResult:
        self._engine.executed_sql.append(str(clause))
        return _FakeResult([("active",), ("archived",)])


class _FakeEngine:
    """Engine stand-in that records the SQL discovery's value sampling issues."""

    def __init__(self, dialect: Any) -> None:
        self.dialect = dialect
        self.executed_sql: list[str] = []

    def connect(self) -> _FakeConnection:
        return _FakeConnection(self)

    def dispose(self) -> None:
        return None


class _FakeInspector:
    """Inspector stand-in driven by an explicit ``{schema: {table: columns}}`` map.

    Every reflection call records the schema it was asked for, so tests can
    assert *how* the inspector was addressed and not merely what came back —
    reflection output genuinely differs between ``schema=None`` and naming the
    default schema explicitly.
    """

    def __init__(
        self,
        *,
        default_schema_name: str | None,
        schema_names: Sequence[str],
        tables_by_schema: dict[str | None, dict[str, list[str]]],
        foreign_keys: dict[tuple[str | None, str], list[dict[str, Any]]] | None = None,
        schema_names_error: Exception | None = None,
    ) -> None:
        self.default_schema_name = default_schema_name
        self._schema_names = list(schema_names)
        self._tables_by_schema = tables_by_schema
        self._foreign_keys = foreign_keys or {}
        self._schema_names_error = schema_names_error
        # (method name, table name or None, schema argument) per reflection call.
        self.calls: list[tuple[str, str | None, str | None]] = []

    def get_schema_names(self) -> list[str]:
        if self._schema_names_error is not None:
            raise self._schema_names_error
        return list(self._schema_names)

    def get_table_names(self, schema: str | None = None) -> list[str]:
        self.calls.append(("get_table_names", None, schema))
        return list(self._tables_by_schema.get(schema, {}))

    def get_columns(self, table_name: str, schema: str | None = None) -> list[dict[str, Any]]:
        self.calls.append(("get_columns", table_name, schema))
        return [
            {"name": column, "type": "TEXT", "nullable": True, "default": None}
            for column in self._tables_by_schema.get(schema, {}).get(table_name, [])
        ]

    def get_pk_constraint(self, table_name: str, schema: str | None = None) -> dict[str, Any]:
        self.calls.append(("get_pk_constraint", table_name, schema))
        return {"constrained_columns": []}

    def get_indexes(self, table_name: str, schema: str | None = None) -> list[dict[str, Any]]:
        self.calls.append(("get_indexes", table_name, schema))
        return []

    def get_foreign_keys(self, table_name: str, schema: str | None = None) -> list[dict[str, Any]]:
        self.calls.append(("get_foreign_keys", table_name, schema))
        return self._foreign_keys.get((schema, table_name), [])

    def schemas_asked_for(self, table_name: str | None) -> set[str | None]:
        """Return every schema argument the inspector saw for one table."""

        return {
            schema for _method, called_table, schema in self.calls if called_table == table_name
        }


def _install_fake_inspection(
    monkeypatch: pytest.MonkeyPatch,
    inspector: _FakeInspector,
    dialect: Any,
) -> _FakeEngine:
    engine = _FakeEngine(dialect)
    monkeypatch.setattr(metadata_service, "create_engine", lambda *_a, **_k: engine)
    monkeypatch.setattr(metadata_service, "inspect", lambda _engine: inspector)
    return engine


def _postgres_connection(session: Session, settings: Settings) -> DatabaseConnection:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    return create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Warehouse",
        provider_type=DatabaseProviderType.POSTGRESQL,
        host="localhost",
        port=5432,
        database_name="warehouse",
        username="reader",
        password="secret",
    )


def test_discover_database_schema_iterates_every_non_system_schema(
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inspector = _FakeInspector(
        default_schema_name="public",
        schema_names=[
            "information_schema",
            "person",
            "pg_catalog",
            "pg_toast",
            "public",
            "sales",
        ],
        tables_by_schema={
            "person": {"customer": ["businessentityid"]},
            # The default schema is reached with schema=None, never by name.
            None: {"migrations": ["version"]},
            "sales": {"customer": ["customerid"], "salesorderheader": ["salesorderid"]},
            "pg_catalog": {"pg_class": ["oid"]},
            "information_schema": {"tables": ["table_name"]},
        },
    )
    _install_fake_inspection(monkeypatch, inspector, postgresql.dialect())
    connection = _postgres_connection(session, settings)

    schema = discover_database_schema(connection, settings)

    assert [qualified_table_name(table) for table in schema.tables] == [
        "person.customer",
        # The default schema stays unqualified, so single-schema behavior is intact.
        "migrations",
        "sales.customer",
        "sales.salesorderheader",
    ]
    assert [table.schema_name for table in schema.tables] == ["person", None, "sales", "sales"]
    # The engine's own schemas are never introspected at all.
    assert inspector.schemas_asked_for(None) == {None, "person", "sales"}


def test_default_schema_is_never_introspected_by_name(
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Regression: naming the default schema changes what reflection returns.

    PostgreSQL renders a serial column's default as
    ``nextval('t_id_seq'::regclass)`` when no schema is given but as
    ``nextval('"public".t_id_seq'::regclass)`` when the schema is named, because
    it cannot assume the reader's search_path. Passing ``schema="public"`` for
    the default schema therefore rewrites every stored column default and
    changes the snapshot's schema_hash for *single-schema* databases — which the
    pinned evaluation dataset hash and stored query-memory keys depend on. Every
    reflection call for a default-schema table must use ``schema=None``.
    """

    inspector = _FakeInspector(
        default_schema_name="public",
        schema_names=["public", "sales"],
        tables_by_schema={
            None: {"migrations": ["version"]},
            "sales": {"orders": ["id"]},
        },
    )
    _install_fake_inspection(monkeypatch, inspector, postgresql.dialect())
    connection = _postgres_connection(session, settings)

    discover_database_schema(connection, settings)

    reflection_calls = {
        (method, table_name, schema)
        for method, table_name, schema in inspector.calls
        if table_name is not None
    }
    assert reflection_calls == {
        ("get_columns", "migrations", None),
        ("get_pk_constraint", "migrations", None),
        ("get_indexes", "migrations", None),
        ("get_foreign_keys", "migrations", None),
        ("get_columns", "orders", "sales"),
        ("get_pk_constraint", "orders", "sales"),
        ("get_indexes", "orders", "sales"),
        ("get_foreign_keys", "orders", "sales"),
    }
    # ...and the table listing itself, which is where the schema loop starts.
    assert ("get_table_names", None, "public") not in inspector.calls
    assert ("get_table_names", None, None) in inspector.calls


def test_discover_database_schema_qualifies_sample_value_queries(
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inspector = _FakeInspector(
        default_schema_name="public",
        schema_names=["public", "sales"],
        tables_by_schema={
            None: {"audit": ["status"]},
            "sales": {"order status": ["status"]},
        },
    )
    engine = _install_fake_inspection(monkeypatch, inspector, postgresql.dialect())
    connection = _postgres_connection(session, settings)

    schema = discover_database_schema(connection, settings)

    assert [table.columns[0].sample_values for table in schema.tables] == [
        ["active", "archived"],
        ["active", "archived"],
    ]
    # The default schema keeps the historical unqualified FROM; a named schema is
    # qualified, and both identifiers go through the dialect's quoting (which
    # quotes only the identifiers that need it, hence the bare `audit`).
    assert "FROM audit " in engine.executed_sql[0]
    assert 'FROM sales."order status" ' in engine.executed_sql[1]


def test_discover_database_schema_qualifies_cross_schema_foreign_keys(
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inspector = _FakeInspector(
        default_schema_name="public",
        schema_names=["public", "sales"],
        tables_by_schema={
            None: {"regions": ["id"]},
            "sales": {"orders": ["id", "region_id", "customer_id"]},
        },
        foreign_keys={
            ("sales", "orders"): [
                {
                    "constrained_columns": ["region_id"],
                    "referred_schema": "public",
                    "referred_table": "regions",
                    "referred_columns": ["id"],
                },
                {
                    # Same-schema keys often omit the referred schema.
                    "constrained_columns": ["customer_id"],
                    "referred_schema": None,
                    "referred_table": "customers",
                    "referred_columns": ["id"],
                },
            ]
        },
    )
    _install_fake_inspection(monkeypatch, inspector, postgresql.dialect())
    connection = _postgres_connection(session, settings)

    schema = discover_database_schema(connection, settings)
    orders = next(table for table in schema.tables if table.name == "orders")

    # A key into the default schema is stored unqualified; a key with no schema
    # of its own inherits the constraining table's schema.
    assert [foreign_key.referred_schema for foreign_key in orders.foreign_keys] == [None, "sales"]


def test_discover_database_schema_falls_back_when_schemas_cannot_be_listed(
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    inspector = _FakeInspector(
        default_schema_name="shop",
        schema_names=[],
        tables_by_schema={None: {"orders": ["id"]}},
        schema_names_error=SQLAlchemyError("no permission"),
    )
    _install_fake_inspection(monkeypatch, inspector, mysql.dialect())
    connection = _postgres_connection(session, settings)

    schema = discover_database_schema(connection, settings)

    assert [table.name for table in schema.tables] == ["orders"]
    assert schema.tables[0].schema_name is None


def test_discover_database_schema_keeps_sqlite_single_namespace(
    tmp_path: Path,
    session: Session,
    settings: Settings,
) -> None:
    target_database_path = tmp_path / "sqlite-schemas.db"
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

    schema = discover_database_schema(database_connection, settings)

    # SQLite's "main" namespace is not a schema anyone qualifies with.
    assert [table.name for table in schema.tables] == ["customers"]
    assert schema.tables[0].schema_name is None


def _adventureworks_connection(
    session: Session, settings: Settings
) -> DatabaseConnection | None:
    """Return a connection to the local AdventureWorks target, or None if down."""

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="AdventureWorks",
        provider_type=DatabaseProviderType.POSTGRESQL,
        host="localhost",
        port=ADVENTUREWORKS_PORT,
        database_name=ADVENTUREWORKS_DATABASE,
        username="postgres",
        password="postgres",
    )
    probe_engine = create_engine(
        f"postgresql+psycopg://postgres:postgres@localhost:{ADVENTUREWORKS_PORT}"
        f"/{ADVENTUREWORKS_DATABASE}",
        connect_args={"connect_timeout": 2},
    )
    try:
        with probe_engine.connect() as probe:
            probe.execute(text("SELECT 1"))
    except SQLAlchemyError:
        return None
    finally:
        probe_engine.dispose()
    return connection


def test_discover_adventureworks_multi_schema_target(
    session: Session,
    settings: Settings,
) -> None:
    """Live check against the multi-schema AdventureWorks target, skipped when down."""

    connection = _adventureworks_connection(session, settings)
    if connection is None:
        pytest.skip(f"AdventureWorks is not reachable on localhost:{ADVENTUREWORKS_PORT}")

    schema = discover_database_schema(connection, settings)

    assert len(schema.tables) == 68
    assert {table.schema_name for table in schema.tables} == ADVENTUREWORKS_SCHEMAS
    # `public` is empty on this target, so nothing is discovered unqualified.
    assert all(table.schema_name is not None for table in schema.tables)

    tables_by_name = {qualified_table_name(table): table for table in schema.tables}
    assert "sales.salesorderheader" in tables_by_name
    assert "person.person" in tables_by_name

    # Sampling reaches into a named schema: persontype is a low-cardinality
    # column, so its real domain is captured rather than left empty.
    person_columns = {column.name: column for column in tables_by_name["person.person"].columns}
    # Bounded scan, so the sample is whatever the first rows hold — it must be a
    # real, non-empty subset of the column's documented domain.
    person_types = person_columns["persontype"].sample_values
    assert person_types
    assert set(person_types) <= {"EM", "GC", "IN", "SC", "SP", "VC"}

    # Cross-schema foreign keys carry the schema they point into.
    order_header = tables_by_name["sales.salesorderheader"]
    referred = {
        (
            tuple(foreign_key.constrained_columns),
            foreign_key.referred_schema,
            foreign_key.referred_table,
        )
        for foreign_key in order_header.foreign_keys
    }
    assert (("billtoaddressid",), "person", "address") in referred
