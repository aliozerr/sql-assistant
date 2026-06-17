from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.database_connection_service import get_database_connection
from sql_assistant.platform.models import DatabaseConnection, SavedReport, User, Workspace
from sql_assistant.platform.query_execution_service import (
    ReadOnlyQueryExecutionError,
    execute_readonly_query,
)
from sql_assistant.platform.query_sql_analysis import get_sqlglot_dialect

# Saved reports re-run the stored SQL straight against the user database, with a
# generous (but bounded) row cap so a report can return more than the chat
# display preview while staying safe.
SAVED_REPORT_ROW_LIMIT = 1000


class DuplicateSavedReportNameError(ValueError):
    """Raised when a saved report name already exists in the workspace."""


class SavedReportRunError(RuntimeError):
    """Raised when a saved report cannot be re-executed."""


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


def run_saved_report(
    session: Session,
    *,
    workspace: Workspace,
    settings: Settings,
    report: SavedReport,
) -> SavedReportRunResult:
    """Re-execute a saved report's stored SQL read-only and return the result."""

    connection = get_database_connection(session, workspace, report.database_connection_id)
    if connection is None:
        raise SavedReportRunError("The report's database connection no longer exists.")
    try:
        result = execute_readonly_query(
            connection,
            settings,
            report.generated_sql,
            dialect=get_sqlglot_dialect(connection.provider_type),
            row_limit=SAVED_REPORT_ROW_LIMIT,
            timeout_seconds=settings.query_execution_timeout_seconds,
        )
    except ReadOnlyQueryExecutionError as error:
        raise SavedReportRunError("The report query could not be executed.") from error

    return SavedReportRunResult(
        columns=result.columns,
        rows=result.rows,
        row_count=result.row_count,
        duration_ms=result.duration_ms,
    )
