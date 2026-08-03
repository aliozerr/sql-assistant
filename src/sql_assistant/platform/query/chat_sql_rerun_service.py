from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.governance.data_access_policy_service import DataAccessPolicyDecision
from sql_assistant.platform.metadata.schema_snapshot_service import (
    load_database_schema_snapshot_or_live,
)
from sql_assistant.platform.models import DatabaseConnection, User, Workspace
from sql_assistant.platform.query.governed_query_service import (
    GovernedQueryPolicyError,
    GovernedQuerySafetyError,
    GovernedQueryValidationError,
    execute_governed_readonly_query,
)
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    ReadOnlyQueryExecutionResult,
    execute_readonly_query,
)
from sql_assistant.platform.query.query_pipeline_service import (
    DEFAULT_QUERY_ROW_LIMIT,
    MAX_QUERY_ROW_LIMIT,
    hash_sql,
)
from sql_assistant.platform.query.query_safety_service import QuerySafetyCheckResult
from sql_assistant.platform.query.query_sql_analysis import get_sqlglot_dialect


class ChatSqlRerunError(RuntimeError):
    """Base error for an edited-SQL rerun failure (maps to a client 4xx)."""


class ChatSqlRerunValidationError(ChatSqlRerunError):
    """Raised when edited SQL fails the read-only validation or safety gate."""


class ChatSqlRerunPolicyDeniedError(ChatSqlRerunValidationError):
    """Raised when edited SQL is blocked by the data access policy.

    Subclasses :class:`ChatSqlRerunValidationError` so existing route
    handlers still catch it and return HTTP 400, but carries the full policy
    decision so the caller can record improvement telemetry with an accurate
    rule and violation count without re-evaluating the policy.
    """

    def __init__(self, message: str, decision: DataAccessPolicyDecision) -> None:
        super().__init__(message)
        self.decision = decision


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

    schema, schema_hash = load_database_schema_snapshot_or_live(
        session, workspace, database_connection, settings
    )
    try:
        governed_result = execute_governed_readonly_query(
            session,
            user=user,
            workspace=workspace,
            database_connection=database_connection,
            settings=settings,
            sql=sql,
            dialect=dialect,
            schema=schema,
            row_limit=row_limit,
            timeout_seconds=settings.query_execution_timeout_seconds,
            execute_query=execute_readonly_query,
        )
    except GovernedQueryValidationError as error:
        raise ChatSqlRerunValidationError(
            str(error) or "The edited SQL failed read-only validation."
        ) from error
    except GovernedQuerySafetyError as error:
        raise ChatSqlRerunValidationError(str(error)) from error
    except GovernedQueryPolicyError as error:
        raise ChatSqlRerunPolicyDeniedError(
            str(error),
            error.decision,
        ) from error
    except ReadOnlyQueryExecutionError as error:
        raise ChatSqlRerunExecutionError(
            "The edited SQL could not be executed against the database."
        ) from error

    return ChatSqlRerunResult(
        sql=sql,
        sql_hash=hash_sql(sql),
        dialect=dialect,
        query_safety=governed_result.query_safety,
        data_access_policy=governed_result.data_access_policy,
        execution=governed_result.execution,
        row_limit=row_limit,
        schema_hash=schema_hash,
    )
