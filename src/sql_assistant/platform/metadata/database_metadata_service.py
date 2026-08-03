"""Target-database introspection: tables, columns, keys, indexes, and routines.

Discovery is **multi-schema**: every non-system schema the connection can see is
introspected, and a table outside the connection's default schema carries its
``schema_name`` so downstream layers (prompt context, safety, policy, ER views)
can address it as ``schema.table``. Tables in the default schema keep
``schema_name = None`` and stay unqualified everywhere, which is what keeps
single-schema databases byte-identical to the pre-multi-schema behavior — see
``schema_snapshot_service`` for the hash-stability contract that depends on it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy import Engine, RowMapping, create_engine, inspect, text
from sqlalchemy.engine import Inspector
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
    """Foreign key metadata discovered from a target database table.

    ``referred_schema`` follows the same convention as ``schema_name`` on a
    table: ``None`` means the connection's default schema, so a single-schema
    database serializes exactly as it did before multi-schema support.
    """

    constrained_columns: list[str]
    referred_table: str | None
    referred_columns: list[str]
    referred_schema: str | None = None


@dataclass(frozen=True)
class DatabaseIndexMetadata:
    """Index metadata discovered from a target database table."""

    name: str
    column_names: list[str]
    is_unique: bool


@dataclass(frozen=True)
class DatabaseTableMetadata:
    """Table metadata discovered from a target database.

    ``schema_name`` is ``None`` for tables in the connection's default schema
    (``public`` on PostgreSQL, the connected database on MySQL, ``main`` on
    SQLite); those stay unqualified everywhere downstream. Any other schema is
    stored verbatim and the table is addressed as ``schema.table``.
    """

    name: str
    schema_name: str | None = None
    columns: list[DatabaseColumnMetadata] = field(default_factory=list)
    primary_key_columns: list[str] = field(default_factory=list)
    foreign_keys: list[DatabaseForeignKeyMetadata] = field(default_factory=list)
    indexes: list[DatabaseIndexMetadata] = field(default_factory=list)


@dataclass(frozen=True)
class DatabaseSchemaMetadata:
    """Schema metadata discovered from a target database connection."""

    tables: list[DatabaseTableMetadata]


def qualify_table_name(schema_name: str | None, table_name: str) -> str:
    """Return ``schema.table`` for a named schema and the bare name otherwise."""

    return f"{schema_name}.{table_name}" if schema_name else table_name


def qualified_table_name(table: DatabaseTableMetadata) -> str:
    """Return the addressable name of a table (qualified only when needed)."""

    return qualify_table_name(table.schema_name, table.name)


def qualified_foreign_key_target(
    foreign_key: DatabaseForeignKeyMetadata,
) -> str | None:
    """Return the addressable name of a foreign key's referred table, if any."""

    if foreign_key.referred_table is None:
        return None
    return qualify_table_name(foreign_key.referred_schema, foreign_key.referred_table)


def build_table_lookup(
    tables: Iterable[DatabaseTableMetadata],
) -> dict[str, DatabaseTableMetadata]:
    """Index tables for case-insensitive lookup by however a statement names them.

    Every table is reachable by its qualified name (``sales.customer``), and
    also by its bare name when exactly one schema owns that name — SQL may leave
    a table unqualified whenever that is unambiguous. A default-schema table
    always keeps the bare name (that *is* its qualified name, and it is what an
    unqualified reference resolves to); a bare name owned by several non-default
    schemas is intentionally absent, so callers see a miss instead of an
    arbitrary winner.
    """

    lookup: dict[str, DatabaseTableMetadata] = {}
    tables_by_bare_name: dict[str, list[DatabaseTableMetadata]] = {}
    for table in tables:
        lookup.setdefault(qualified_table_name(table).casefold(), table)
        tables_by_bare_name.setdefault(table.name.casefold(), []).append(table)
    for bare_name, candidates in tables_by_bare_name.items():
        if bare_name not in lookup and len(candidates) == 1:
            lookup[bare_name] = candidates[0]
    return lookup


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


# Schemas that hold engine internals rather than user data. Matched
# case-insensitively; the prefix lists cover the generated families (PostgreSQL
# ``pg_toast*``/``pg_temp*``, SQL Server's ``db_*`` fixed database roles).
_SYSTEM_SCHEMA_NAMES: dict[str, frozenset[str]] = {
    "postgresql": frozenset({"pg_catalog", "information_schema"}),
    "mysql": frozenset({"mysql", "sys", "performance_schema", "information_schema"}),
    "mssql": frozenset({"sys", "information_schema"}),
}
_SYSTEM_SCHEMA_PREFIXES: dict[str, tuple[str, ...]] = {
    "postgresql": ("pg_",),
    "mssql": ("db_",),
}
# Every supported engine keeps its SQL standard catalog here, so an unrecognized
# dialect still skips it rather than introspecting the catalog as user data.
_COMMON_SYSTEM_SCHEMA_NAMES = frozenset({"information_schema"})


def is_system_schema_name(schema_name: str, dialect_name: str) -> bool:
    """Return whether a schema belongs to the engine rather than to the user."""

    normalized = schema_name.casefold()
    system_names = _SYSTEM_SCHEMA_NAMES.get(dialect_name, _COMMON_SYSTEM_SCHEMA_NAMES)
    if normalized in system_names:
        return True
    return normalized.startswith(_SYSTEM_SCHEMA_PREFIXES.get(dialect_name, ()))


def _discoverable_schema_names(
    inspector: Inspector,
    dialect_name: str,
    default_schema_name: str | None,
) -> list[str | None]:
    """Return the schemas to introspect, with the engine's own schemas removed.

    The connection's default schema is returned as ``None``, which makes every
    inspector call for it identical to the single-schema code this replaced.
    That is load-bearing, not cosmetic: reflection results differ when a schema
    is named explicitly. PostgreSQL renders a serial column's default as
    ``nextval('category_category_id_seq'::regclass)`` with no schema argument
    but as ``nextval('"public".category_category_id_seq'::regclass)`` with
    ``schema="public"`` (it cannot assume the reader's ``search_path``), so
    naming the default schema would change every stored column default — and
    therefore every single-schema database's ``schema_hash``.

    SQLite has no real schema namespace (``main`` plus optional ATTACHed
    databases), so it keeps the historical single-namespace behavior of asking
    the inspector for the default schema only. Any listing failure degrades to
    the same single-namespace behavior instead of breaking discovery.
    """

    if dialect_name == "sqlite":
        return [None]
    try:
        schema_names = inspector.get_schema_names()
    except (SQLAlchemyError, NotImplementedError):
        return [None]
    discoverable: list[str | None] = [
        None if schema_name == default_schema_name else schema_name
        for schema_name in schema_names
        if not is_system_schema_name(schema_name, dialect_name)
    ]
    return discoverable or [None]


def _stored_schema_name(schema_name: str | None, default_schema_name: str | None) -> str | None:
    """Return the schema name to store: ``None`` for the default schema."""

    if schema_name is None or schema_name == default_schema_name:
        return None
    return schema_name


def discover_database_schema(
    connection: DatabaseConnection,
    settings: Settings,
) -> DatabaseSchemaMetadata:
    """Discover tables, columns, keys, and indexes from a target database.

    Every non-system schema is introspected. Tables in the connection's default
    schema are stored unqualified (``schema_name = None``); tables in any other
    schema carry their schema so downstream layers can qualify them.
    """

    url = build_sqlalchemy_url(connection, settings)
    engine: Engine | None = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        return discover_schema_metadata_from_engine(
            engine, sample_values=settings.schema_value_sampling_enabled
        )
    finally:
        if engine is not None:
            engine.dispose()


def discover_schema_metadata_from_engine(
    engine: Engine,
    *,
    sample_values: bool = True,
) -> DatabaseSchemaMetadata:
    """Introspect an already-open engine, schema by schema.

    Shared by connection discovery and by the evaluation dataset linter, so both
    produce the same metadata (and therefore the same schema hash) for the same
    database. The default schema is always introspected with ``schema=None`` —
    see :func:`_discoverable_schema_names` for why naming it explicitly would
    change the reflected column defaults.
    """

    inspector = inspect(engine)
    default_schema_name = inspector.default_schema_name
    tables = [
        _discover_table_metadata(
            engine,
            inspector,
            table_name,
            schema_name=schema_name,
            default_schema_name=default_schema_name,
            sample_values=sample_values,
        )
        for schema_name in _discoverable_schema_names(
            inspector, engine.dialect.name, default_schema_name
        )
        for table_name in inspector.get_table_names(schema=schema_name)
    ]
    return DatabaseSchemaMetadata(tables=tables)


def _sample_distinct_values(
    engine: Engine,
    table_name: str,
    column_name: str,
    data_type: str,
    *,
    schema_name: str | None = None,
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
    # Dialect-quoted identifiers: the schema/table/column names come from the
    # inspector, never from user input, and are still quoted so odd identifiers
    # (mixed case, reserved words) address the intended object.
    qualified_table = preparer.quote(table_name)
    if schema_name:
        qualified_table = f"{preparer.quote_schema(schema_name)}.{qualified_table}"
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
    engine: Engine,
    inspector: Inspector,
    table_name: str,
    *,
    schema_name: str | None = None,
    default_schema_name: str | None = None,
    sample_values: bool = True,
) -> DatabaseTableMetadata:
    """Discover metadata for a single target database table.

    ``schema_name`` is already in stored form: ``None`` for the connection's
    default schema, which is also exactly what every inspector call receives for
    it, so a default-schema table reflects identically to the single-schema code
    this replaced. ``default_schema_name`` is needed only to recognize a foreign
    key that names the default schema explicitly and store it as ``None``.
    """

    raw_columns = cast(list[dict[str, Any]], inspector.get_columns(table_name, schema=schema_name))
    primary_key = cast(
        dict[str, Any], inspector.get_pk_constraint(table_name, schema=schema_name)
    )
    indexes_raw = cast(list[dict[str, Any]], inspector.get_indexes(table_name, schema=schema_name))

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
                    engine,
                    table_name,
                    str(column["name"]),
                    str(column["type"]),
                    schema_name=schema_name,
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
            # Same-schema foreign keys often omit the referred schema; falling
            # back to the constraining table's schema keeps the target
            # addressable with the same qualified name as the table itself.
            referred_schema=_stored_schema_name(
                _optional_string(foreign_key.get("referred_schema")) or schema_name,
                default_schema_name,
            ),
        )
        for foreign_key in cast(
            list[dict[str, Any]], inspector.get_foreign_keys(table_name, schema=schema_name)
        )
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
        schema_name=schema_name,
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
    """Discover stored procedures and functions from a target database.

    SQLAlchemy's inspector has no routine reflection, so routines are read from
    ``information_schema`` directly. The PostgreSQL query is already
    multi-schema (it excludes the system catalogs and keeps ``routine_schema``
    on every row); MySQL scopes routines to the connected database because a
    MySQL schema *is* a database; SQLite has no routines at all.
    """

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
