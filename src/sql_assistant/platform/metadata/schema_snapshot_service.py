from __future__ import annotations

import json
from hashlib import sha256

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseForeignKeyMetadata,
    DatabaseIndexMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
    try_discover_database_schema,
)
from sql_assistant.platform.models import (
    DatabaseConnection,
    DatabaseSchemaSnapshot,
    Workspace,
)


def create_database_schema_snapshot(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    schema: DatabaseSchemaMetadata,
) -> DatabaseSchemaSnapshot:
    """Replace cached schema metadata so sampled values do not accumulate."""

    delete_database_schema_snapshots(session, workspace, database_connection)
    schema_json = serialize_database_schema_metadata(schema)
    snapshot = DatabaseSchemaSnapshot(
        workspace=workspace,
        database_connection=database_connection,
        schema_hash=hash_schema_json(schema_json),
        table_count=len(schema.tables),
        schema_json=schema_json,
    )
    session.add(snapshot)
    session.flush()
    return snapshot


def get_latest_database_schema_snapshot(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
) -> DatabaseSchemaSnapshot | None:
    """Return the newest schema snapshot for a database connection."""

    statement = (
        select(DatabaseSchemaSnapshot)
        .where(
            DatabaseSchemaSnapshot.workspace_id == workspace.id,
            DatabaseSchemaSnapshot.database_connection_id == database_connection.id,
        )
        .order_by(DatabaseSchemaSnapshot.created_at.desc(), DatabaseSchemaSnapshot.id.desc())
        .limit(1)
    )
    return session.scalars(statement).one_or_none()


def load_database_schema_snapshot_or_live(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    settings: Settings,
) -> tuple[DatabaseSchemaMetadata, str | None]:
    """Return schema metadata for a connection: latest snapshot, then live discovery.

    Mirrors the pipeline's snapshot-then-live resolution and is shared by every
    caller that needs a connection's schema to reason about a statement (the
    edited-SQL rerun and the saved-report data access policy gate). Returns the
    snapshot's ``schema_hash`` when a snapshot is used and ``None`` for a
    live-discovered schema. When no schema is available at all, returns an empty
    schema so downstream analysis still runs; a rule-bearing data access policy
    then fails closed on the empty schema, and read-only execution stays the
    ultimate authority on validity.
    """

    snapshot = get_latest_database_schema_snapshot(session, workspace, database_connection)
    if snapshot is not None:
        return deserialize_database_schema_metadata(snapshot.schema_json), snapshot.schema_hash

    schema, _schema_error = try_discover_database_schema(database_connection, settings)
    if schema is not None:
        return schema, None

    return DatabaseSchemaMetadata(tables=[]), None


def delete_database_schema_snapshots(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
) -> int:
    """Delete cached schema snapshots for a database connection."""

    statement = select(DatabaseSchemaSnapshot).where(
        DatabaseSchemaSnapshot.workspace_id == workspace.id,
        DatabaseSchemaSnapshot.database_connection_id == database_connection.id,
    )
    snapshots = list(session.scalars(statement).all())
    for snapshot in snapshots:
        session.delete(snapshot)
    session.flush()
    return len(snapshots)


def deserialize_database_schema_metadata(
    schema_json: dict[str, object],
) -> DatabaseSchemaMetadata:
    """Convert persisted schema JSON back into schema metadata dataclasses."""

    table_payloads = schema_json.get("tables")
    tables = (
        [
            _deserialize_table_metadata(table_payload)
            for table_payload in table_payloads
            if isinstance(table_payload, dict)
        ]
        if isinstance(table_payloads, list)
        else []
    )
    return DatabaseSchemaMetadata(tables=tables)


def serialize_database_schema_metadata(schema: DatabaseSchemaMetadata) -> dict[str, object]:
    """Convert schema metadata dataclasses into stable JSON.

    ``schema_name`` and ``referred_schema`` are **omitted** when they are
    ``None`` (the connection's default schema). That omission is a hard
    compatibility contract, not a size optimization: it keeps snapshots written
    before multi-schema support byte-identical to snapshots written after it for
    a single-schema database, so ``hash_schema_json`` does not drift and pinned
    evaluation schema hashes plus stored query-memory compatibility keys stay
    valid. Only a database that really has tables outside its default schema
    gets new keys — and therefore a new hash.
    """

    return {
        "tables": [
            {
                "name": table.name,
                **({"schema_name": table.schema_name} if table.schema_name else {}),
                "columns": [
                    {
                        "name": column.name,
                        "data_type": column.data_type,
                        "is_nullable": column.is_nullable,
                        "default": column.default,
                        "sample_values": column.sample_values,
                    }
                    for column in table.columns
                ],
                "primary_key_columns": table.primary_key_columns,
                "foreign_keys": [
                    {
                        "constrained_columns": foreign_key.constrained_columns,
                        "referred_table": foreign_key.referred_table,
                        "referred_columns": foreign_key.referred_columns,
                        **(
                            {"referred_schema": foreign_key.referred_schema}
                            if foreign_key.referred_schema
                            else {}
                        ),
                    }
                    for foreign_key in table.foreign_keys
                ],
                "indexes": [
                    {
                        "name": index.name,
                        "column_names": index.column_names,
                        "is_unique": index.is_unique,
                    }
                    for index in table.indexes
                ],
            }
            for table in schema.tables
        ]
    }


def hash_schema_json(schema_json: dict[str, object]) -> str:
    """Return a stable schema hash for a serialized schema snapshot.

    The hash captures **structure** only (tables, columns, types, keys, indexes).
    Sampled example values are data, not identity — they change as rows change —
    so they are stripped before hashing to keep query-memory schema compatibility
    stable across re-snapshots.

    Schema qualification participates in the hash only when it exists: because
    ``serialize_database_schema_metadata`` omits default-schema qualifiers, a
    single-schema database hashes exactly as it did before multi-schema support,
    while moving a table into a second schema is real structural drift and
    changes the hash.
    """

    return sha256(
        json.dumps(_structural_schema_json(schema_json), sort_keys=True).encode("utf-8")
    ).hexdigest()


def _structural_schema_json(schema_json: dict[str, object]) -> dict[str, object]:
    """Return a copy of the serialized schema without sampled column values."""

    tables = schema_json.get("tables")
    if not isinstance(tables, list):
        return schema_json
    structural_tables = []
    for table in tables:
        if not isinstance(table, dict):
            structural_tables.append(table)
            continue
        table_copy = dict(table)
        columns = table_copy.get("columns")
        if isinstance(columns, list):
            table_copy["columns"] = [
                {key: value for key, value in column.items() if key != "sample_values"}
                if isinstance(column, dict)
                else column
                for column in columns
            ]
        structural_tables.append(table_copy)
    return {**schema_json, "tables": structural_tables}


def _deserialize_table_metadata(payload: dict[str, object]) -> DatabaseTableMetadata:
    return DatabaseTableMetadata(
        name=_string_value(payload.get("name")),
        # Absent on snapshots written before multi-schema support, which is
        # exactly the "default schema" meaning the field carries.
        schema_name=_optional_string(payload.get("schema_name")),
        columns=[
            _deserialize_column_metadata(column_payload)
            for column_payload in _list_of_dicts(payload.get("columns"))
        ],
        primary_key_columns=_list_of_strings(payload.get("primary_key_columns")),
        foreign_keys=[
            _deserialize_foreign_key_metadata(foreign_key_payload)
            for foreign_key_payload in _list_of_dicts(payload.get("foreign_keys"))
        ],
        indexes=[
            _deserialize_index_metadata(index_payload)
            for index_payload in _list_of_dicts(payload.get("indexes"))
        ],
    )


def _deserialize_column_metadata(payload: dict[str, object]) -> DatabaseColumnMetadata:
    return DatabaseColumnMetadata(
        name=_string_value(payload.get("name")),
        data_type=_string_value(payload.get("data_type")),
        is_nullable=bool(payload.get("is_nullable", True)),
        default=_optional_string(payload.get("default")),
        sample_values=_list_of_strings(payload.get("sample_values")),
    )


def _deserialize_foreign_key_metadata(
    payload: dict[str, object],
) -> DatabaseForeignKeyMetadata:
    return DatabaseForeignKeyMetadata(
        constrained_columns=_list_of_strings(payload.get("constrained_columns")),
        referred_table=_optional_string(payload.get("referred_table")),
        referred_columns=_list_of_strings(payload.get("referred_columns")),
        referred_schema=_optional_string(payload.get("referred_schema")),
    )


def _deserialize_index_metadata(payload: dict[str, object]) -> DatabaseIndexMetadata:
    return DatabaseIndexMetadata(
        name=_string_value(payload.get("name")),
        column_names=_list_of_strings(payload.get("column_names")),
        is_unique=bool(payload.get("is_unique", False)),
    )


def _list_of_dicts(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _list_of_strings(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _string_value(value: object) -> str:
    return value if isinstance(value, str) else ""
