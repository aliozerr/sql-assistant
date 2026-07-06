from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy import Engine, RowMapping, create_engine, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from sql_assistant.core.config import Settings
from sql_assistant.platform.metadata.database_connection_test_service import build_sqlalchemy_url
from sql_assistant.platform.models import DatabaseConnection, DatabaseProviderType


@dataclass(frozen=True)
class DatabaseColumnMetadata:
    """Column metadata discovered from a target database table."""

    name: str
    data_type: str
    is_nullable: bool
    default: str | None = None
    # A few example values for low-cardinality (categorical/flag) columns, so the
    # model knows a column's real domain (e.g. a flag holds 0/1, not 'yes'/'no').
    # Empty for high-cardinality columns, ids, or unsampleable types.
    sample_values: list[str] = field(default_factory=list)


# Sampling bounds: a column counts as low-cardinality only if it has at most this
# many distinct values within the first SAMPLE_SCAN_ROWS rows; each value string
# is truncated so the prompt stays small.
SAMPLE_MAX_DISTINCT_VALUES = 10
SAMPLE_SCAN_ROWS = 1000
SAMPLE_VALUE_MAX_CHARS = 60
# Types that cannot be meaningfully (or safely/cheaply) sampled as categories.
_UNSAMPLEABLE_TYPE_TERMS = (
    "blob",
    "byte",
    "binary",
    "json",
    "xml",
    "uuid",
    "geometry",
    "geography",
    "vector",
    "array",
    "clob",
    "lob",
    "raw",
    "image",
    "tsvector",
)


# Columns whose name suggests a secret or sensitive value are never sampled, even
# if low-cardinality, so such values never reach the model's prompt.
_SENSITIVE_COLUMN_TERMS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "private_key",
    "salt",
    "ssn",
    "social_security",
    "credit_card",
    "card_number",
    "cvv",
    "salary",
    "compensation",
)


def _is_sampleable_type(data_type: str) -> bool:
    normalized = data_type.casefold()
    return not any(term in normalized for term in _UNSAMPLEABLE_TYPE_TERMS)


def _is_sensitive_column_name(name: str) -> bool:
    normalized = name.casefold()
    return any(term in normalized for term in _SENSITIVE_COLUMN_TERMS)


@dataclass(frozen=True)
class DatabaseForeignKeyMetadata:
    """Foreign key metadata discovered from a target database table."""

    constrained_columns: list[str]
    referred_table: str | None
    referred_columns: list[str]


@dataclass(frozen=True)
class DatabaseIndexMetadata:
    """Index metadata discovered from a target database table."""

    name: str
    column_names: list[str]
    is_unique: bool


@dataclass(frozen=True)
class DatabaseTableMetadata:
    """Table metadata discovered from a target database."""

    name: str
    columns: list[DatabaseColumnMetadata] = field(default_factory=list)
    primary_key_columns: list[str] = field(default_factory=list)
    foreign_keys: list[DatabaseForeignKeyMetadata] = field(default_factory=list)
    indexes: list[DatabaseIndexMetadata] = field(default_factory=list)


@dataclass(frozen=True)
class DatabaseSchemaMetadata:
    """Schema metadata discovered from a target database connection."""

    tables: list[DatabaseTableMetadata]


@dataclass(frozen=True)
class DatabaseRoutineParameterMetadata:
    """Routine parameter metadata discovered from a target database."""

    name: str | None
    data_type: str | None
    mode: str | None
    ordinal_position: int | None


@dataclass(frozen=True)
class DatabaseRoutineMetadata:
    """Stored procedure or function metadata discovered from a target database."""

    schema_name: str | None
    name: str
    routine_type: str
    return_type: str | None
    parameters: list[DatabaseRoutineParameterMetadata] = field(default_factory=list)


@dataclass(frozen=True)
class DatabaseRoutinesMetadata:
    """Routine metadata discovered from a target database connection."""

    routines: list[DatabaseRoutineMetadata]


def _string_list(value: object) -> list[str]:
    """Convert SQLAlchemy inspector list values into strings."""

    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _optional_string(value: object) -> str | None:
    """Convert SQLAlchemy inspector optional values into strings."""

    return value if isinstance(value, str) else None


def _optional_int(value: object) -> int | None:
    """Convert SQL query values into optional integers."""

    return value if isinstance(value, int) else None


def discover_database_schema(
    connection: DatabaseConnection,
    settings: Settings,
) -> DatabaseSchemaMetadata:
    """Discover tables, columns, keys, and indexes from a target database."""

    url = build_sqlalchemy_url(connection, settings)
    engine: Engine | None = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        inspector = inspect(engine)
        tables = [
            _discover_table_metadata(
                engine, table_name, sample_values=settings.schema_value_sampling_enabled
            )
            for table_name in inspector.get_table_names()
        ]
    finally:
        if engine is not None:
            engine.dispose()

    return DatabaseSchemaMetadata(tables=tables)


def _sample_distinct_values(
    engine: Engine, table_name: str, column_name: str, data_type: str
) -> list[str]:
    """Return up to N distinct values for a low-cardinality column, else empty.

    Bounded read-only probe: it scans at most ``SAMPLE_SCAN_ROWS`` rows and keeps
    the values only when the column has at most ``SAMPLE_MAX_DISTINCT_VALUES``
    distinct non-null values in that window (so ids/free text/continuous numbers
    are skipped). Any failure degrades to an empty list — sampling never breaks
    discovery.
    """

    if not _is_sampleable_type(data_type) or _is_sensitive_column_name(column_name):
        return []
    preparer = engine.dialect.identifier_preparer
    qualified_column = preparer.quote(column_name)
    qualified_table = preparer.quote(table_name)
    sql = (
        f"SELECT DISTINCT {qualified_column} AS sample_value FROM "
        f"(SELECT {qualified_column} FROM {qualified_table} "
        f"WHERE {qualified_column} IS NOT NULL LIMIT {SAMPLE_SCAN_ROWS}) sampled "
        f"LIMIT {SAMPLE_MAX_DISTINCT_VALUES + 1}"
    )
    try:
        with engine.connect() as target_connection:
            rows = target_connection.execute(text(sql)).fetchall()
    except Exception:  # noqa: BLE001 - sampling is best-effort; never break discovery
        return []
    if len(rows) > SAMPLE_MAX_DISTINCT_VALUES:
        return []
    # Sort for deterministic, readable output (and stable across re-snapshots).
    return sorted(str(row[0])[:SAMPLE_VALUE_MAX_CHARS] for row in rows)


def _discover_table_metadata(
    engine: Engine, table_name: str, *, sample_values: bool = True
) -> DatabaseTableMetadata:
    """Discover metadata for a single target database table."""

    inspector = inspect(engine)
    raw_columns = cast(list[dict[str, Any]], inspector.get_columns(table_name))
    primary_key = cast(dict[str, Any], inspector.get_pk_constraint(table_name))
    indexes_raw = cast(list[dict[str, Any]], inspector.get_indexes(table_name))

    # High-cardinality by construction: skip primary-key and unique-index columns
    # (ids) so we neither waste probes nor leak per-row identifiers.
    skip_columns = set(_string_list(primary_key.get("constrained_columns")))
    for index in indexes_raw:
        if index.get("unique"):
            skip_columns.update(_string_list(index.get("column_names")))

    columns = [
        DatabaseColumnMetadata(
            name=str(column["name"]),
            data_type=str(column["type"]),
            is_nullable=bool(column.get("nullable", True)),
            default=_optional_string(column.get("default")),
            sample_values=(
                []
                if not sample_values or str(column["name"]) in skip_columns
                else _sample_distinct_values(
                    engine, table_name, str(column["name"]), str(column["type"])
                )
            ),
        )
        for column in raw_columns
    ]

    foreign_keys = [
        DatabaseForeignKeyMetadata(
            constrained_columns=_string_list(foreign_key.get("constrained_columns")),
            referred_table=_optional_string(foreign_key.get("referred_table")),
            referred_columns=_string_list(foreign_key.get("referred_columns")),
        )
        for foreign_key in cast(list[dict[str, Any]], inspector.get_foreign_keys(table_name))
    ]
    indexes = [
        DatabaseIndexMetadata(
            name=str(index["name"]),
            column_names=_string_list(index.get("column_names")),
            is_unique=bool(index.get("unique", False)),
        )
        for index in indexes_raw
    ]

    return DatabaseTableMetadata(
        name=table_name,
        columns=columns,
        primary_key_columns=_string_list(primary_key.get("constrained_columns")),
        foreign_keys=foreign_keys,
        indexes=indexes,
    )


def try_discover_database_schema(
    connection: DatabaseConnection,
    settings: Settings,
) -> tuple[DatabaseSchemaMetadata | None, str | None]:
    """Discover database schema and return an error message instead of raising."""

    try:
        return discover_database_schema(connection, settings), None
    except (SQLAlchemyError, ValueError) as error:
        return None, f"Database schema discovery failed: {error.__class__.__name__}"


def discover_database_routines(
    connection: DatabaseConnection,
    settings: Settings,
) -> DatabaseRoutinesMetadata:
    """Discover stored procedures and functions from a target database."""

    url = build_sqlalchemy_url(connection, settings)
    engine: Engine | None = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        if connection.provider_type == DatabaseProviderType.POSTGRESQL:
            routines = _discover_postgresql_routines(engine)
        elif connection.provider_type == DatabaseProviderType.MYSQL:
            routines = _discover_mysql_routines(engine)
        elif connection.provider_type == DatabaseProviderType.SQLITE:
            routines = []
        else:
            raise ValueError(f"Unsupported database provider: {connection.provider_type.value}")
    finally:
        if engine is not None:
            engine.dispose()

    return DatabaseRoutinesMetadata(routines=routines)


def _discover_postgresql_routines(engine: Engine) -> list[DatabaseRoutineMetadata]:
    """Discover PostgreSQL routines from information_schema."""

    with engine.connect() as connection:
        routine_rows = connection.execute(
            text(
                """
                SELECT routine_schema, routine_name, routine_type, data_type
                FROM information_schema.routines
                WHERE routine_schema NOT IN ('pg_catalog', 'information_schema')
                ORDER BY routine_schema, routine_name
                """
            )
        ).mappings()
        parameter_rows = connection.execute(
            text(
                """
                SELECT specific_schema, specific_name, parameter_name, data_type,
                       parameter_mode, ordinal_position
                FROM information_schema.parameters
                WHERE specific_schema NOT IN ('pg_catalog', 'information_schema')
                ORDER BY specific_schema, specific_name, ordinal_position
                """
            )
        ).mappings()

        parameters_by_routine = _group_parameters_by_routine(parameter_rows)
        return [
            _routine_from_row(
                row,
                schema_key="routine_schema",
                name_key="routine_name",
                type_key="routine_type",
                return_type_key="data_type",
                parameters=parameters_by_routine.get(
                    (_optional_string(row.get("routine_schema")), str(row["routine_name"])),
                    [],
                ),
            )
            for row in routine_rows
        ]


def _discover_mysql_routines(engine: Engine) -> list[DatabaseRoutineMetadata]:
    """Discover MySQL routines from information_schema."""

    with engine.connect() as connection:
        routine_rows = connection.execute(
            text(
                """
                SELECT routine_schema, routine_name, routine_type, data_type
                FROM information_schema.routines
                WHERE routine_schema = DATABASE()
                ORDER BY routine_schema, routine_name
                """
            )
        ).mappings()
        parameter_rows = connection.execute(
            text(
                """
                SELECT specific_schema, specific_name, parameter_name, data_type,
                       parameter_mode, ordinal_position
                FROM information_schema.parameters
                WHERE specific_schema = DATABASE()
                ORDER BY specific_schema, specific_name, ordinal_position
                """
            )
        ).mappings()

        parameters_by_routine = _group_parameters_by_routine(parameter_rows)
        return [
            _routine_from_row(
                row,
                schema_key="routine_schema",
                name_key="routine_name",
                type_key="routine_type",
                return_type_key="data_type",
                parameters=parameters_by_routine.get(
                    (_optional_string(row.get("routine_schema")), str(row["routine_name"])),
                    [],
                ),
            )
            for row in routine_rows
        ]


def _group_parameters_by_routine(
    parameter_rows: Iterable[RowMapping],
) -> dict[tuple[str | None, str], list[DatabaseRoutineParameterMetadata]]:
    """Group information_schema parameter rows by routine identifier."""

    parameters_by_routine: dict[tuple[str | None, str], list[DatabaseRoutineParameterMetadata]] = {}
    for row in parameter_rows:
        routine_key = (_optional_string(row.get("specific_schema")), str(row["specific_name"]))
        parameters_by_routine.setdefault(routine_key, []).append(
            DatabaseRoutineParameterMetadata(
                name=_optional_string(row.get("parameter_name")),
                data_type=_optional_string(row.get("data_type")),
                mode=_optional_string(row.get("parameter_mode")),
                ordinal_position=_optional_int(row.get("ordinal_position")),
            )
        )
    return parameters_by_routine


def _routine_from_row(
    row: RowMapping,
    schema_key: str,
    name_key: str,
    type_key: str,
    return_type_key: str,
    parameters: list[DatabaseRoutineParameterMetadata],
) -> DatabaseRoutineMetadata:
    """Convert an information_schema routine row into routine metadata."""

    return DatabaseRoutineMetadata(
        schema_name=_optional_string(row.get(schema_key)),
        name=str(row[name_key]),
        routine_type=str(row[type_key]),
        return_type=_optional_string(row.get(return_type_key)),
        parameters=parameters,
    )


def try_discover_database_routines(
    connection: DatabaseConnection,
    settings: Settings,
) -> tuple[DatabaseRoutinesMetadata | None, str | None]:
    """Discover database routines and return an error message instead of raising."""

    try:
        return discover_database_routines(connection, settings), None
    except (SQLAlchemyError, ValueError) as error:
        return None, f"Database routine discovery failed: {error.__class__.__name__}"
