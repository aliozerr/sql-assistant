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
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_committed_maintenance_run,
    fail_committed_maintenance_run_after_rollback,
)
from sql_assistant.platform.workspace.chat_retention_service import (
    prune_old_chat_sessions,
)

TASK_NAME = "chat_history_prune"


@dataclass(frozen=True)
class ChatHistoryPruneResult:
    """Summary of a persisted chat-history retention run."""

    deleted_session_count: int
    retention_days: int
    pruned_at: datetime
    maintenance_run_id: UUID


def prune_chat_history(
    session: Session,
    *,
    retention_days: int,
    now: datetime | None = None,
) -> ChatHistoryPruneResult:
    """Prune expired chat history and durably record the maintenance outcome."""

    resolved_now = now or datetime.now(UTC)
    maintenance_run = create_committed_maintenance_run(
        session,
        task_name=TASK_NAME,
        metadata={"retention_days": retention_days},
        now=resolved_now,
    )
    try:
        deleted_session_count = prune_old_chat_sessions(
            session,
            retention_days=retention_days,
            now=resolved_now,
        )
        complete_maintenance_run(
            session,
            maintenance_run,
            status=MaintenanceRunStatus.SUCCEEDED,
            summary={"deleted_session_count": deleted_session_count},
            now=resolved_now,
        )
        session.commit()
    except Exception as error:
        fail_committed_maintenance_run_after_rollback(
            session,
            maintenance_run.id,
            summary={"retention_days": retention_days},
            error_code="chat_history_prune_failed",
            error_message=str(error),
            now=resolved_now,
        )
        raise
    return ChatHistoryPruneResult(
        deleted_session_count=deleted_session_count,
        retention_days=retention_days,
        pruned_at=resolved_now,
        maintenance_run_id=maintenance_run.id,
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Run the persisted chat-history retention command."""

    settings = get_settings()
    parser = argparse.ArgumentParser(
        description="Delete inactive SQL Assistant chat sessions and persisted result rows."
    )
    parser.add_argument(
        "--retention-days",
        type=int,
        default=settings.chat_history_retention_days,
        help="Delete chat sessions inactive for longer than this many days.",
    )
    args = parser.parse_args(argv)

    with get_session_factory()() as session:
        result = prune_chat_history(session, retention_days=args.retention_days)

    print(
        json.dumps(
            {
                "deleted_session_count": result.deleted_session_count,
                "maintenance_run_id": str(result.maintenance_run_id),
                "retention_days": result.retention_days,
            },
            sort_keys=True,
        )
    )
