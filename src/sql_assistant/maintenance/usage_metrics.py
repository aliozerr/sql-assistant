from __future__ import annotations

from datetime import datetime

from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    MaintenanceRun,
    MaintenanceRunStatus,
    User,
    Workspace,
)
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_committed_maintenance_run,
    fail_committed_maintenance_run_after_rollback,
)
from sql_assistant.platform.observability.usage_event_service import (
    delete_usage_events_for_workspace,
)

TASK_NAME = "reset_usage_metrics"


def reset_workspace_usage_metrics(
    session: Session,
    workspace: Workspace,
    *,
    user: User | None = None,
    now: datetime | None = None,
) -> MaintenanceRun:
    """Delete a workspace's usage events, recording the work as a maintenance run."""

    maintenance_run = create_committed_maintenance_run(
        session,
        task_name=TASK_NAME,
        workspace=workspace,
        user=user,
        now=now,
    )
    try:
        deleted_count = delete_usage_events_for_workspace(session, workspace)
        complete_maintenance_run(
            session,
            maintenance_run,
            status=MaintenanceRunStatus.SUCCEEDED,
            summary={"deleted_event_count": deleted_count},
            now=now,
        )
        session.commit()
    except Exception as error:
        fail_committed_maintenance_run_after_rollback(
            session,
            maintenance_run.id,
            error_code="reset_usage_metrics_failed",
            error_message=str(error),
            now=now,
        )
        raise
    return maintenance_run
