from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import SessionLocal
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.database_connection_service import get_database_connection
from sql_assistant.platform.maintenance_run_service import (
    complete_maintenance_run,
    create_maintenance_run,
)
from sql_assistant.platform.models import MaintenanceRunStatus, Workspace
from sql_assistant.platform.query_memory_embedding_service import (
    DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    QueryMemoryEmbeddingBackfillResult,
    backfill_query_memory_embeddings,
)
from sql_assistant.platform.service import get_workspace_by_id, get_workspace_by_slug

TASK_NAME = "query_memory_embedding_backfill"


@dataclass(frozen=True)
class QueryMemoryEmbeddingBackfillCommandResult:
    """Secretless summary for a query memory embedding backfill command."""

    backfill: QueryMemoryEmbeddingBackfillResult
    workspace_id: UUID
    database_connection_id: UUID | None
    limit: int
    ran_at: datetime
    maintenance_run_id: UUID


def run_query_memory_embedding_backfill(
    session: Session,
    *,
    settings: Settings,
    workspace: Workspace,
    database_connection_id: UUID | None = None,
    limit: int = DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    now: datetime | None = None,
) -> QueryMemoryEmbeddingBackfillCommandResult:
    """Run a bounded embedding backfill and record maintenance/audit summaries."""

    resolved_now = now or datetime.now(UTC)
    normalized_limit = max(1, min(limit, MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT))
    if database_connection_id is not None:
        database_connection = get_database_connection(
            session,
            workspace,
            database_connection_id,
        )
        if database_connection is None:
            raise ValueError("Database connection was not found in the workspace.")

    maintenance_run = create_maintenance_run(
        session,
        task_name=TASK_NAME,
        workspace=workspace,
        metadata={
            "database_connection_id": (
                str(database_connection_id) if database_connection_id is not None else None
            ),
            "limit": normalized_limit,
        },
        now=resolved_now,
    )
    result = backfill_query_memory_embeddings(
        session,
        workspace,
        settings,
        database_connection_id=database_connection_id,
        limit=normalized_limit,
    )
    summary = _backfill_summary(result)
    complete_maintenance_run(
        session,
        maintenance_run,
        status=MaintenanceRunStatus.SUCCEEDED,
        summary=summary,
        now=resolved_now,
    )
    create_audit_log(
        session,
        event_type="query_memory_embeddings.backfilled",
        workspace=workspace,
        metadata={
            **summary,
            "database_connection_id": (
                str(database_connection_id) if database_connection_id is not None else None
            ),
            "limit": normalized_limit,
            "maintenance_run_id": str(maintenance_run.id),
        },
    )
    session.commit()
    return QueryMemoryEmbeddingBackfillCommandResult(
        backfill=result,
        workspace_id=workspace.id,
        database_connection_id=database_connection_id,
        limit=normalized_limit,
        ran_at=resolved_now,
        maintenance_run_id=maintenance_run.id,
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Run a bounded query memory embedding backfill maintenance command."""

    parser = argparse.ArgumentParser(
        description="Backfill SQL Assistant query memory embeddings.",
    )
    workspace_group = parser.add_mutually_exclusive_group(required=True)
    workspace_group.add_argument("--workspace-id", type=UUID)
    workspace_group.add_argument("--workspace-slug")
    parser.add_argument("--database-connection-id", type=UUID, default=None)
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
        help=(
            f"Maximum approved memories to inspect (1-{MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT})."
        ),
    )
    args = parser.parse_args(argv)
    settings = get_settings()

    with SessionLocal() as session:
        workspace = _resolve_workspace(
            session,
            workspace_id=args.workspace_id,
            workspace_slug=args.workspace_slug,
        )
        result = run_query_memory_embedding_backfill(
            session,
            settings=settings,
            workspace=workspace,
            database_connection_id=args.database_connection_id,
            limit=args.limit,
        )

    print(json.dumps(_serialize_result(result), sort_keys=True))


def _resolve_workspace(
    session: Session,
    *,
    workspace_id: UUID | None,
    workspace_slug: str | None,
) -> Workspace:
    workspace = (
        get_workspace_by_id(session, workspace_id)
        if workspace_id is not None
        else get_workspace_by_slug(session, workspace_slug or "")
    )
    if workspace is None:
        raise ValueError("Workspace was not found.")
    return workspace


def _backfill_summary(
    result: QueryMemoryEmbeddingBackfillResult,
) -> dict[str, object]:
    return {
        "attempted": result.attempted,
        "embedded": result.embedded,
        "failed": result.failed,
        "skipped": result.skipped,
    }


def _serialize_result(
    result: QueryMemoryEmbeddingBackfillCommandResult,
) -> dict[str, object]:
    return {
        **_backfill_summary(result.backfill),
        "database_connection_id": (
            str(result.database_connection_id)
            if result.database_connection_id is not None
            else None
        ),
        "limit": result.limit,
        "maintenance_run_id": str(result.maintenance_run_id),
        "ran_at": result.ran_at.isoformat(),
        "workspace_id": str(result.workspace_id),
    }
