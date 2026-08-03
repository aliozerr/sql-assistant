from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.governance.data_access_policy_service import (
    DataAccessPolicyDecision,
    evaluate_data_access_policy,
)
from sql_assistant.platform.metadata.database_connection_service import get_database_connection
from sql_assistant.platform.metadata.schema_snapshot_service import (
    load_database_schema_snapshot_or_live,
)
from sql_assistant.platform.models import DatabaseConnection, SavedReport, User, Workspace
from sql_assistant.platform.query.governed_query_service import (
    GovernedQueryPolicyError,
    GovernedQuerySafetyError,
    GovernedQueryValidationError,
    execute_governed_readonly_query,
)
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    execute_readonly_query,
)
from sql_assistant.platform.query.query_sql_analysis import get_sqlglot_dialect

# Saved reports re-run the stored SQL straight against the user database, with a
# generous (but bounded) row cap so a report can return more than the chat
# display preview while staying safe.
SAVED_REPORT_ROW_LIMIT = 1000


class DuplicateSavedReportNameError(ValueError):
    """Raised when a saved report name already exists in the workspace."""


class SavedReportRunError(RuntimeError):
    """Raised when a saved report cannot be re-executed."""


class SavedReportPolicyError(RuntimeError):
    """Raised when a saved report's SQL is blocked by the data access policy.

    Kept distinct from :class:`SavedReportRunError` so callers can map a policy
    denial to a 400 (a caller-visible access decision) while an execution
    failure stays a 422.
    """


@dataclass(frozen=True)
class SavedReportRunResult:
    columns: list[str]
    rows: list[dict[str, object]]
    row_count: int
    duration_ms: int


def normalize_saved_report_name(name: str) -> str:
    return name.strip()


def get_saved_report_by_name(
    session: Session, workspace: Workspace, name: str
) -> SavedReport | None:
    statement = select(SavedReport).where(
        SavedReport.workspace_id == workspace.id,
        SavedReport.name == normalize_saved_report_name(name),
    )
    return session.scalars(statement).first()


def list_saved_reports(session: Session, workspace: Workspace) -> list[SavedReport]:
    statement = (
        select(SavedReport)
        .where(SavedReport.workspace_id == workspace.id)
        .order_by(SavedReport.created_at.desc())
    )
    return list(session.scalars(statement).all())


def list_saved_reports_by_ids(
    session: Session, workspace: Workspace, report_ids: Iterable[UUID]
) -> list[SavedReport]:
    """Return the workspace's saved reports for the given ids, in id order.

    Ids that do not exist in this workspace are simply absent, so callers that
    map ids to their connection fail closed on anything they cannot resolve.
    """

    candidate_ids = set(report_ids)
    if not candidate_ids:
        return []
    statement = select(SavedReport).where(
        SavedReport.workspace_id == workspace.id,
        SavedReport.id.in_(candidate_ids),
    )
    return list(session.scalars(statement).all())


def get_saved_report(
    session: Session, workspace: Workspace, report_id: UUID
) -> SavedReport | None:
    statement = select(SavedReport).where(
        SavedReport.id == report_id,
        SavedReport.workspace_id == workspace.id,
    )
    return session.scalars(statement).first()


def create_saved_report(
    session: Session,
    *,
    workspace: Workspace,
    user: User,
    name: str,
    question: str,
    database_connection: DatabaseConnection,
    generated_sql: str,
    sql_hash: str | None,
    visualization: dict[str, object] | None,
) -> SavedReport:
    """Persist a reusable report from an answered question."""

    normalized_name = normalize_saved_report_name(name)
    if get_saved_report_by_name(session, workspace, normalized_name) is not None:
        raise DuplicateSavedReportNameError("A report with this name already exists.")

    report = SavedReport(
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        database_connection_id=database_connection.id,
        name=normalized_name,
        question=question.strip(),
        generated_sql=generated_sql,
        sql_hash=sql_hash,
        visualization_json=visualization,
    )
    session.add(report)
    session.flush()
    return report


def delete_saved_report(session: Session, report: SavedReport) -> None:
    session.delete(report)
    session.flush()


def evaluate_saved_report_policy(
    session: Session,
    *,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    settings: Settings,
    sql: str,
    acting_user: User | None,
) -> DataAccessPolicyDecision:
    """Evaluate stored report SQL against the connection's data access policy.

    Loads the connection schema (latest snapshot, then live discovery) and runs
    the shared evaluator for ``acting_user``. Owners/admins bypass via the
    evaluator's manager check; a rule-bearing connection with no resolvable user
    or schema fails closed (denied). Connections without rules short-circuit to
    ``not_applicable`` with zero behavior change.
    """

    dialect = get_sqlglot_dialect(database_connection.provider_type)
    schema, _schema_hash = load_database_schema_snapshot_or_live(
        session, workspace, database_connection, settings
    )
    return evaluate_data_access_policy(
        session,
        user=acting_user,
        workspace=workspace,
        database_connection=database_connection,
        sql=sql,
        dialect=dialect,
        schema=schema,
    )


def run_saved_report(
    session: Session,
    *,
    workspace: Workspace,
    settings: Settings,
    report: SavedReport,
    acting_user: User | None = None,
) -> SavedReportRunResult:
    """Re-execute a saved report's stored SQL read-only and return the result.

    The stored SQL is re-evaluated against the connection's data access policy
    for ``acting_user`` on every run, so a report can never read past a deny
    rule added after it was saved. Owners/admins bypass via the evaluator's
    manager check; when the connection carries rules and ``acting_user`` is
    ``None`` (or its reads cannot be resolved), evaluation fails closed and the
    run is denied with :class:`SavedReportPolicyError`.
    """

    connection = get_database_connection(session, workspace, report.database_connection_id)
    if connection is None:
        raise SavedReportRunError("The report's database connection no longer exists.")

    dialect = get_sqlglot_dialect(connection.provider_type)
    schema, _schema_hash = load_database_schema_snapshot_or_live(
        session, workspace, connection, settings
    )
    try:
        governed_result = execute_governed_readonly_query(
            session,
            user=acting_user,
            workspace=workspace,
            database_connection=connection,
            settings=settings,
            sql=report.generated_sql,
            dialect=dialect,
            schema=schema,
            row_limit=SAVED_REPORT_ROW_LIMIT,
            timeout_seconds=settings.query_execution_timeout_seconds,
            execute_query=execute_readonly_query,
        )
    except GovernedQueryPolicyError as error:
        raise SavedReportPolicyError(str(error)) from error
    except (GovernedQueryValidationError, GovernedQuerySafetyError) as error:
        raise SavedReportRunError("The report query failed the SQL safety gates.") from error
    except ReadOnlyQueryExecutionError as error:
        raise SavedReportRunError("The report query could not be executed.") from error

    result = governed_result.execution
    return SavedReportRunResult(
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        duration_ms=result.duration_ms,
    )
