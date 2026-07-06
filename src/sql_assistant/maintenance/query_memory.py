from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_session_factory
from sql_assistant.platform.memory.query_memory_embedding_service import (
    DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    QueryMemoryEmbeddingBackfillResult,
    backfill_query_memory_embeddings,
)
from sql_assistant.platform.memory.query_memory_service import build_query_memory_review_metadata
from sql_assistant.platform.metadata.database_connection_service import get_database_connection
from sql_assistant.platform.models import (
    ChatMessageFeedback,
    MaintenanceRunStatus,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    Workspace,
)
from sql_assistant.platform.observability.abuse_guard_service import normalize_bounded_limit
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_committed_maintenance_run,
    fail_committed_maintenance_run_after_rollback,
)
from sql_assistant.platform.workspace.service import get_workspace_by_id, get_workspace_by_slug

EMBEDDING_BACKFILL_TASK_NAME = "query_memory_embedding_backfill"
REVIEW_RECALCULATION_TASK_NAME = "query_memory_review_recalculation"
DEFAULT_QUERY_MEMORY_RECALCULATION_LIMIT = 200
MAX_QUERY_MEMORY_RECALCULATION_LIMIT = 1000


@dataclass(frozen=True)
class QueryMemoryEmbeddingBackfillCommandResult:
    """Secretless summary for a query memory embedding backfill command."""

    backfill: QueryMemoryEmbeddingBackfillResult
    workspace_id: UUID
    database_connection_id: UUID | None
    limit: int
    ran_at: datetime
    maintenance_run_id: UUID


@dataclass(frozen=True)
class QueryMemoryReviewRecalculationCommandResult:
    """Secretless summary for a query memory review recalculation command."""

    inspected: int
    updated: int
    workspace_id: UUID
    database_connection_id: UUID | None
    candidate_status: QueryMemoryCandidateStatus | None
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
    normalized_limit = normalize_bounded_limit(
        limit,
        max_limit=MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    )
    if database_connection_id is not None:
        database_connection = get_database_connection(
            session,
            workspace,
            database_connection_id,
        )
        if database_connection is None:
            raise ValueError("Database connection was not found in the workspace.")

    maintenance_run = create_committed_maintenance_run(
        session,
        task_name=EMBEDDING_BACKFILL_TASK_NAME,
        workspace=workspace,
        metadata={
            "database_connection_id": (
                str(database_connection_id) if database_connection_id is not None else None
            ),
            "limit": normalized_limit,
        },
        now=resolved_now,
    )
    try:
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
                    str(database_connection_id)
                    if database_connection_id is not None
                    else None
                ),
                "limit": normalized_limit,
                "maintenance_run_id": str(maintenance_run.id),
            },
        )
        session.commit()
    except Exception as error:
        fail_committed_maintenance_run_after_rollback(
            session,
            maintenance_run.id,
            summary={"limit": normalized_limit},
            error_code="query_memory_embedding_backfill_failed",
            error_message=str(error),
            now=resolved_now,
        )
        raise
    return QueryMemoryEmbeddingBackfillCommandResult(
        backfill=result,
        workspace_id=workspace.id,
        database_connection_id=database_connection_id,
        limit=normalized_limit,
        ran_at=resolved_now,
        maintenance_run_id=maintenance_run.id,
    )


def run_query_memory_review_recalculation(
    session: Session,
    *,
    workspace: Workspace,
    database_connection_id: UUID | None = None,
    candidate_status: QueryMemoryCandidateStatus | None = None,
    limit: int = DEFAULT_QUERY_MEMORY_RECALCULATION_LIMIT,
    now: datetime | None = None,
) -> QueryMemoryReviewRecalculationCommandResult:
    """Recalculate bounded query memory health/recommendation metadata."""

    resolved_now = now or datetime.now(UTC)
    normalized_limit = normalize_bounded_limit(
        limit,
        max_limit=MAX_QUERY_MEMORY_RECALCULATION_LIMIT,
    )
    if database_connection_id is not None:
        database_connection = get_database_connection(
            session,
            workspace,
            database_connection_id,
        )
        if database_connection is None:
            raise ValueError("Database connection was not found in the workspace.")

    maintenance_run = create_committed_maintenance_run(
        session,
        task_name=REVIEW_RECALCULATION_TASK_NAME,
        workspace=workspace,
        metadata={
            "candidate_status": candidate_status.value if candidate_status is not None else None,
            "database_connection_id": (
                str(database_connection_id) if database_connection_id is not None else None
            ),
            "limit": normalized_limit,
        },
        now=resolved_now,
    )
    try:
        candidates = _list_query_memory_candidates_for_recalculation(
            session,
            workspace,
            database_connection_id=database_connection_id,
            candidate_status=candidate_status,
            limit=normalized_limit,
        )
        updated_count = 0
        for candidate in candidates:
            feedback_summary = _build_feedback_summary(candidate)
            recalculated_metadata = build_query_memory_review_metadata(
                candidate,
                feedback_summary=feedback_summary,
            )
            if candidate.review_metadata_json != recalculated_metadata:
                candidate.review_metadata_json = recalculated_metadata
                session.add(candidate)
                updated_count += 1

        summary: dict[str, object] = {"inspected": len(candidates), "updated": updated_count}
        complete_maintenance_run(
            session,
            maintenance_run,
            status=MaintenanceRunStatus.SUCCEEDED,
            summary=summary,
            now=resolved_now,
        )
        create_audit_log(
            session,
            event_type="query_memory_review.recalculated",
            workspace=workspace,
            metadata={
                **summary,
                "candidate_status": (
                    candidate_status.value if candidate_status is not None else None
                ),
                "database_connection_id": (
                    str(database_connection_id)
                    if database_connection_id is not None
                    else None
                ),
                "limit": normalized_limit,
                "maintenance_run_id": str(maintenance_run.id),
            },
        )
        session.commit()
    except Exception as error:
        fail_committed_maintenance_run_after_rollback(
            session,
            maintenance_run.id,
            summary={"limit": normalized_limit},
            error_code="query_memory_review_recalculation_failed",
            error_message=str(error),
            now=resolved_now,
        )
        raise
    return QueryMemoryReviewRecalculationCommandResult(
        inspected=len(candidates),
        updated=updated_count,
        workspace_id=workspace.id,
        database_connection_id=database_connection_id,
        candidate_status=candidate_status,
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

    with get_session_factory()() as session:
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


def recalculate_main(argv: Sequence[str] | None = None) -> None:
    """Run bounded query memory health/recommendation recalculation."""

    parser = argparse.ArgumentParser(
        description="Recalculate SQL Assistant query memory review metadata.",
    )
    workspace_group = parser.add_mutually_exclusive_group(required=True)
    workspace_group.add_argument("--workspace-id", type=UUID)
    workspace_group.add_argument("--workspace-slug")
    parser.add_argument("--database-connection-id", type=UUID, default=None)
    parser.add_argument(
        "--status",
        choices=[status.value for status in QueryMemoryCandidateStatus],
        default=None,
        help="Optional candidate status filter.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_QUERY_MEMORY_RECALCULATION_LIMIT,
        help=(f"Maximum memories to inspect (1-{MAX_QUERY_MEMORY_RECALCULATION_LIMIT})."),
    )
    args = parser.parse_args(argv)

    with get_session_factory()() as session:
        workspace = _resolve_workspace(
            session,
            workspace_id=args.workspace_id,
            workspace_slug=args.workspace_slug,
        )
        result = run_query_memory_review_recalculation(
            session,
            workspace=workspace,
            database_connection_id=args.database_connection_id,
            candidate_status=(
                QueryMemoryCandidateStatus(args.status) if args.status is not None else None
            ),
            limit=args.limit,
        )

    print(json.dumps(_serialize_recalculation_result(result), sort_keys=True))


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


def _list_query_memory_candidates_for_recalculation(
    session: Session,
    workspace: Workspace,
    *,
    database_connection_id: UUID | None,
    candidate_status: QueryMemoryCandidateStatus | None,
    limit: int,
) -> list[QueryMemoryCandidate]:
    statement = select(QueryMemoryCandidate).where(
        QueryMemoryCandidate.workspace_id == workspace.id
    )
    if database_connection_id is not None:
        statement = statement.where(
            QueryMemoryCandidate.database_connection_id == database_connection_id
        )
    if candidate_status is not None:
        statement = statement.where(QueryMemoryCandidate.status == candidate_status)
    statement = statement.order_by(
        QueryMemoryCandidate.updated_at.asc(),
        QueryMemoryCandidate.id.asc(),
    ).limit(limit)
    return list(session.scalars(statement).all())


def _build_feedback_summary(candidate: QueryMemoryCandidate) -> dict[str, object]:
    if candidate.assistant_message is None:
        return _empty_feedback_summary()

    feedback_entries = list(candidate.assistant_message.feedback)
    if not feedback_entries:
        return _empty_feedback_summary()

    latest_feedback = max(
        feedback_entries,
        key=lambda feedback: (feedback.updated_at, feedback.id),
    )
    counts = _count_feedback_ratings(feedback_entries)
    return {
        "total": len(feedback_entries),
        "positive": counts["positive"],
        "negative": counts["negative"],
        "neutral": counts["neutral"],
        "latest_rating": latest_feedback.rating.value,
        "latest_reason": latest_feedback.reason,
    }


def _empty_feedback_summary() -> dict[str, object]:
    return {
        "total": 0,
        "positive": 0,
        "negative": 0,
        "neutral": 0,
        "latest_rating": None,
        "latest_reason": None,
    }


def _count_feedback_ratings(
    feedback_entries: list[ChatMessageFeedback],
) -> dict[str, int]:
    counts = {"positive": 0, "negative": 0, "neutral": 0}
    for feedback in feedback_entries:
        counts[feedback.rating.value] += 1
    return counts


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


def _serialize_recalculation_result(
    result: QueryMemoryReviewRecalculationCommandResult,
) -> dict[str, object]:
    return {
        "candidate_status": (
            result.candidate_status.value if result.candidate_status is not None else None
        ),
        "database_connection_id": (
            str(result.database_connection_id)
            if result.database_connection_id is not None
            else None
        ),
        "inspected": result.inspected,
        "limit": result.limit,
        "maintenance_run_id": str(result.maintenance_run_id),
        "ran_at": result.ran_at.isoformat(),
        "updated": result.updated,
        "workspace_id": str(result.workspace_id),
    }
