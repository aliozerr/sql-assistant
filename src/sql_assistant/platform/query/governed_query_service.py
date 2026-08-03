from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.governance.data_access_policy_service import (
    POLICY_STATUS_DENIED,
    POLICY_STATUS_NOT_APPLICABLE,
    DataAccessPolicyDecision,
    evaluate_data_access_policy,
)
from sql_assistant.platform.metadata.database_metadata_service import DatabaseSchemaMetadata
from sql_assistant.platform.models import DatabaseConnection, User, Workspace
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionResult,
    execute_readonly_query,
)
from sql_assistant.platform.query.query_safety_service import (
    QuerySafetyCheckResult,
    evaluate_generated_sql_safety,
)
from sql_assistant.sql.validator import SQLValidationResult, validate_readonly_sql

ReadOnlyQueryExecutor = Callable[..., ReadOnlyQueryExecutionResult]


class GovernedQueryGateError(RuntimeError):
    """Base error for a query rejected before target-database execution."""


class GovernedQueryValidationError(GovernedQueryGateError):
    """Raised when SQL fails the central read-only validator."""

    def __init__(self, result: SQLValidationResult) -> None:
        super().__init__("; ".join(result.errors) or "SQL validation failed.")
        self.result = result


class GovernedQuerySafetyError(GovernedQueryGateError):
    """Raised when SQL cannot be proven aligned with the known schema."""

    def __init__(self, result: QuerySafetyCheckResult) -> None:
        super().__init__(
            "; ".join(result.warnings)
            or "SQL failed the deterministic schema safety check."
        )
        self.result = result


class GovernedQueryPolicyError(GovernedQueryGateError):
    """Raised when connection data-access policy denies the statement."""

    def __init__(self, decision: DataAccessPolicyDecision) -> None:
        super().__init__(
            " ".join(decision.violations)
            or "SQL is blocked by the workspace data access policy."
        )
        self.decision = decision


@dataclass(frozen=True)
class GovernedQueryResult:
    """Successful result plus every decision made by the ordered gate chain."""

    validation: SQLValidationResult
    query_safety: QuerySafetyCheckResult
    data_access_policy: DataAccessPolicyDecision
    execution: ReadOnlyQueryExecutionResult


def execute_governed_readonly_query(
    platform_session: Session | None,
    *,
    user: User | None,
    workspace: Workspace | None,
    database_connection: DatabaseConnection,
    settings: Settings,
    sql: str,
    dialect: str,
    schema: DatabaseSchemaMetadata,
    row_limit: int,
    timeout_seconds: int,
    execute_query: ReadOnlyQueryExecutor = execute_readonly_query,
) -> GovernedQueryResult:
    """Validate, safety-check, authorize, then execute one read-only query.

    Offline callers without a platform session have no policy store and receive
    an explicit ``not_applicable`` decision. Every persisted application
    surface supplies both the session and workspace and therefore fails closed
    when policy context is incomplete.
    """

    validation = validate_readonly_sql(sql, dialect=dialect)
    if not validation.is_valid:
        raise GovernedQueryValidationError(validation)

    query_safety = evaluate_generated_sql_safety(
        sql=sql,
        dialect=dialect,
        schema=schema,
        validation_passed=True,
    )
    if query_safety.status != "passed":
        raise GovernedQuerySafetyError(query_safety)

    if platform_session is None:
        policy = DataAccessPolicyDecision(status=POLICY_STATUS_NOT_APPLICABLE)
    elif workspace is None:
        policy = DataAccessPolicyDecision(
            status=POLICY_STATUS_DENIED,
            violations=["Data access policy requires a workspace context."],
        )
    else:
        policy = evaluate_data_access_policy(
            platform_session,
            user=user,
            workspace=workspace,
            database_connection=database_connection,
            sql=sql,
            dialect=dialect,
            schema=schema,
        )
    if policy.is_denied:
        raise GovernedQueryPolicyError(policy)

    execution = execute_query(
        database_connection,
        settings,
        sql,
        dialect=dialect,
        row_limit=row_limit,
        timeout_seconds=timeout_seconds,
    )
    return GovernedQueryResult(
        validation=validation,
        query_safety=query_safety,
        data_access_policy=policy,
        execution=execution,
    )
