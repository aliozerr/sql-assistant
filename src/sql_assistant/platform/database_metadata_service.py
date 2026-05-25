from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, cast

from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.exc import SQLAlchemyError

from sql_assistant.core.config import Settings
from sql_assistant.platform.database_connection_test_service import build_sqlalchemy_url
from sql_assistant.platform.models import DatabaseConnection


@dataclass(frozen=True)
class DatabaseColumnMetadata:
    """Column metadata discovered from a target database table."""

    name: str
    data_type: str
    is_nullable: bool
    default: str | None = None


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


def _string_list(value: object) -> list[str]:
    """Convert SQLAlchemy inspector list values into strings."""

    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _optional_string(value: object) -> str | None:
    """Convert SQLAlchemy inspector optional values into strings."""

    return value if isinstance(value, str) else None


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
            _discover_table_metadata(engine, table_name)
            for table_name in inspector.get_table_names()
        ]
    finally:
        if engine is not None:
            engine.dispose()

    return DatabaseSchemaMetadata(tables=tables)


def _discover_table_metadata(engine: Engine, table_name: str) -> DatabaseTableMetadata:
    """Discover metadata for a single target database table."""

    inspector = inspect(engine)
    columns = [
        DatabaseColumnMetadata(
            name=str(column["name"]),
            data_type=str(column["type"]),
            is_nullable=bool(column.get("nullable", True)),
            default=_optional_string(column.get("default")),
        )
        for column in cast(list[dict[str, Any]], inspector.get_columns(table_name))
    ]

    primary_key = cast(dict[str, Any], inspector.get_pk_constraint(table_name))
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
        for index in cast(list[dict[str, Any]], inspector.get_indexes(table_name))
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
