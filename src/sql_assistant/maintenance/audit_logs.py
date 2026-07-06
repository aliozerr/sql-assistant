from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from sql_assistant.core.config import get_settings
from sql_assistant.db.session import get_session_factory
from sql_assistant.platform.models import MaintenanceRunStatus
from sql_assistant.platform.observability.audit_service import prune_old_audit_logs
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_committed_maintenance_run,
    fail_committed_maintenance_run_after_rollback,
)

TASK_NAME = "audit_log_prune"


@dataclass(frozen=True)
class AuditLogPruneResult:
    """Summary of an audit log prune maintenance run."""

    deleted_count: int
    retention_days: int
    pruned_at: datetime | None
    maintenance_run_id: UUID | None = None


def prune_audit_logs(
    session: Session,
    retention_days: int,
    *,
    now: datetime | None = None,
) -> AuditLogPruneResult:
    """Prune expired audit logs and commit the transaction."""

    resolved_now = now or datetime.now(UTC)
    maintenance_run = create_committed_maintenance_run(
        session,
        task_name=TASK_NAME,
        metadata={"retention_days": retention_days},
        now=resolved_now,
    )
    try:
        deleted_count = prune_old_audit_logs(
            session,
            retention_days=retention_days,
            now=resolved_now,
        )
        complete_maintenance_run(
            session,
            maintenance_run,
            status=MaintenanceRunStatus.SUCCEEDED,
            summary={"deleted_count": deleted_count},
            now=resolved_now,
        )
        session.commit()
    except Exception as error:
        fail_committed_maintenance_run_after_rollback(
            session,
            maintenance_run.id,
            summary={"retention_days": retention_days},
            error_code="audit_log_prune_failed",
            error_message=str(error),
            now=resolved_now,
        )
        raise
    return AuditLogPruneResult(
        deleted_count=deleted_count,
        retention_days=retention_days,
        pruned_at=resolved_now,
        maintenance_run_id=maintenance_run.id,
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Run the audit log retention maintenance command."""

    settings = get_settings()
    parser = argparse.ArgumentParser(description="Prune expired SQL Assistant audit logs.")
    parser.add_argument(
        "--retention-days",
        type=int,
        default=settings.audit_log_retention_days,
        help="Delete audit logs older than this many days.",
    )
    args = parser.parse_args(argv)

    with get_session_factory()() as session:
        result = prune_audit_logs(session, retention_days=args.retention_days)

    print(
        json.dumps(
            {
                "deleted_count": result.deleted_count,
                "maintenance_run_id": (
                    str(result.maintenance_run_id)
                    if result.maintenance_run_id is not None
                    else None
                ),
                "retention_days": args.retention_days,
            },
            sort_keys=True,
        )
    )
