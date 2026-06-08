from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    MaintenanceRun,
    MaintenanceRunStatus,
    User,
    Workspace,
)


def create_maintenance_run(
    session: Session,
    *,
    task_name: str,
    workspace: Workspace | None = None,
    user: User | None = None,
    metadata: dict[str, object] | None = None,
    now: datetime | None = None,
) -> MaintenanceRun:
    """Create a secretless maintenance run status record."""

    resolved_now = now or datetime.now(UTC)
    maintenance_run = MaintenanceRun(
        workspace=workspace,
        user=user,
        task_name=task_name,
        status=MaintenanceRunStatus.RUNNING,
        started_at=resolved_now,
        metadata_json=metadata or {},
        summary_json={},
    )
    session.add(maintenance_run)
    session.flush()
    return maintenance_run


def complete_maintenance_run(
    session: Session,
    maintenance_run: MaintenanceRun,
    *,
    status: MaintenanceRunStatus,
    summary: dict[str, object] | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    now: datetime | None = None,
) -> MaintenanceRun:
    """Mark a maintenance run complete with a bounded secretless summary."""

    if status == MaintenanceRunStatus.RUNNING:
        raise ValueError("Completed maintenance runs cannot remain running.")
    maintenance_run.status = status
    maintenance_run.completed_at = now or datetime.now(UTC)
    maintenance_run.summary_json = summary or {}
    maintenance_run.error_code = error_code
    maintenance_run.error_message = _truncate_error_message(error_message)
    session.add(maintenance_run)
    session.flush()
    return maintenance_run


def list_maintenance_runs_for_workspace(
    session: Session,
    workspace: Workspace,
    *,
    limit: int = 20,
) -> list[MaintenanceRun]:
    """Return recent workspace-scoped maintenance runs newest first."""

    statement = (
        select(MaintenanceRun)
        .where(MaintenanceRun.workspace_id == workspace.id)
        .order_by(MaintenanceRun.started_at.desc(), MaintenanceRun.id.desc())
        .limit(limit)
    )
    return list(session.scalars(statement).all())


def _truncate_error_message(error_message: str | None) -> str | None:
    if error_message is None:
        return None
    return error_message[:240]
