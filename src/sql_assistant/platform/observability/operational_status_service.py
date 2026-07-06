from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from sql_assistant.platform.models import MaintenanceRun, Workspace
from sql_assistant.platform.observability.maintenance_run_service import (
    list_maintenance_runs_for_workspace,
)


@dataclass(frozen=True)
class WorkspaceOperationalStatus:
    """Secretless operational status for a workspace."""

    maintenance_runs: list[MaintenanceRun]


def get_workspace_operational_status(
    session: Session,
    workspace: Workspace,
    *,
    maintenance_run_limit: int = 10,
) -> WorkspaceOperationalStatus:
    """Return bounded operational status data for workspace administrators."""

    return WorkspaceOperationalStatus(
        maintenance_runs=list_maintenance_runs_for_workspace(
            session,
            workspace,
            limit=maintenance_run_limit,
        ),
    )
