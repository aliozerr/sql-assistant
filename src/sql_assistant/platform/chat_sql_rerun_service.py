from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.data_access_policy_service import (
    DataAccessPolicyDecision,
    evaluate_data_access_policy,
)
from sql_assistant.platform.database_metadata_service import (
    DatabaseSchemaMetadata,
    try_discover_database_schema,
)
from sql_assistant.platform.models import DatabaseConnection, User, Workspace
from sql_assistant.platform.query_execution_service import (
    ReadOnlyQueryExecutionError,
    ReadOnlyQueryExecutionResult,
    execute_readonly_query,
)
from sql_assistant.platform.query_pipeline_service import (
    DEFAULT_QUERY_ROW_LIMIT,
    MAX_QUERY_ROW_LIMIT,
    hash_sql,
)
from sql_assistant.platform.query_safety_service import (
    QuerySafetyCheckResult,
    evaluate_generated_sql_safety,
)
from sql_assistant.platform.query_sql_analysis import get_sqlglot_dialect
from sql_assistant.platform.schema_snapshot_service import (
    deserialize_database_schema_metadata,
    get_latest_database_schema_snapshot,
)
from sql_assistant.sql.validator import validate_readonly_sql


class ChatSqlRerunError(RuntimeError):
    """Base error for an edited-SQL rerun failure (maps to a client 4xx)."""


class ChatSqlRerunValidationError(ChatSqlRerunError):
    """Raised when edited SQL fails the read-only validation or safety gate."""


class ChatSqlRerunExecutionError(ChatSqlRerunError):
    """Raised when validated edited SQL cannot be executed read-only."""


@dataclass(frozen=True)
class ChatSqlRerunResult:
    """Outcome of running the read-only gate over user-edited SQL."""

    sql: str
    sql_hash: str
    dialect: str
    query_safety: QuerySafetyCheckResult
    data_access_policy: DataAccessPolicyDecision
    execution: ReadOnlyQueryExecutionResult
    row_limit: int
    schema_hash: str | None


def resolve_rerun_row_limit(source_metadata: dict[str, object]) -> int:
    """Return the bounded result row limit for a rerun of an assistant message.

    Preserves the row limit the pipeline used for the source message so an
    edited query pages the same way as the original answer, clamped to the
    pipeline's own bounds; falls back to the pipeline default otherwise.
    """

    sql_execution = source_metadata.get("sql_execution")
    if isinstance(sql_execution, dict):
        row_limit = sql_execution.get("row_limit")
        if isinstance(row_limit, int) and not isinstance(row_limit, bool):
            return max(1, min(row_limit, MAX_QUERY_ROW_LIMIT))
    return DEFAULT_QUERY_ROW_LIMIT


def rerun_edited_sql(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    settings: Settings,
    sql: str,
    row_limit: int = DEFAULT_QUERY_ROW_LIMIT,
) -> ChatSqlRerunResult:
    """Validate, safety-check, and execute user-edited read-only SQL.

    Runs the exact same gate the SQL pipeline applies to generated SQL and in
    the same order — :func:`validate_readonly_sql`, then
    :func:`evaluate_generated_sql_safety`, then the workspace data access
    policy, then bounded read-only execution via
    :func:`execute_readonly_query` — with the pipeline's row cap and the shared
    execution timeout. Fails closed on any validation, safety, or policy
    failure so a manual edit can never smuggle past the pipeline's guards.
    """

    dialect = get_sqlglot_dialect(database_connection.provider_type)

    validation = validate_readonly_sql(sql, dialect=dialect)
    if not validation.is_valid:
        raise ChatSqlRerunValidationError(
            "; ".join(validation.errors) or "The edited SQL failed read-only validation."
        )

    schema, schema_hash = _load_database_schema(
        session, workspace, database_connection, settings
    )
    query_safety = evaluate_generated_sql_safety(
        sql=sql,
        dialect=dialect,
        schema=schema,
        validation_passed=True,
    )
    if query_safety.status == "failed":
        raise ChatSqlRerunValidationError(
            "The edited SQL failed the deterministic safety check."
        )

    data_access_policy = evaluate_data_access_policy(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        sql=sql,
        dialect=dialect,
        schema=schema,
    )
    if data_access_policy.is_denied:
        raise ChatSqlRerunValidationError(
            " ".join(data_access_policy.violations)
            or "The edited SQL is blocked by the workspace data access policy."
        )

    try:
        execution = execute_readonly_query(
            database_connection,
            settings,
            sql,
            dialect=dialect,
            row_limit=row_limit,
            timeout_seconds=settings.query_execution_timeout_seconds,
        )
    except ReadOnlyQueryExecutionError as error:
        raise ChatSqlRerunExecutionError(
            "The edited SQL could not be executed against the database."
        ) from error

    return ChatSqlRerunResult(
        sql=sql,
        sql_hash=hash_sql(sql),
        dialect=dialect,
        query_safety=query_safety,
        data_access_policy=data_access_policy,
        execution=execution,
        row_limit=row_limit,
        schema_hash=schema_hash,
    )


def _load_database_schema(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    settings: Settings,
) -> tuple[DatabaseSchemaMetadata, str | None]:
    """Return schema metadata for the safety check (snapshot, then discovery).

    Mirrors the pipeline's snapshot-then-live resolution. When schema is
    unavailable, fall back to an empty schema so the deterministic safety
    analysis still runs; unknown-reference warnings stay advisory and read-only
    execution remains the ultimate authority on whether a query is valid.
    """

    snapshot = get_latest_database_schema_snapshot(session, workspace, database_connection)
    if snapshot is not None:
        return deserialize_database_schema_metadata(snapshot.schema_json), snapshot.schema_hash

    schema, _schema_error = try_discover_database_schema(database_connection, settings)
    if schema is not None:
        return schema, None

    return DatabaseSchemaMetadata(tables=[]), None
