from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.memory.query_memory_embedding_service import (
    DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    backfill_query_memory_embeddings,
    ensure_query_memory_embedding,
)
from sql_assistant.platform.memory.query_memory_service import (
    build_query_memory_review_metadata,
    get_query_memory_candidate,
    list_query_memory_candidates,
    update_query_memory_candidate_review,
)
from sql_assistant.platform.metadata.database_connection_service import get_database_connection
from sql_assistant.platform.models import (
    ChatMessageFeedback,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    User,
    WorkspaceRole,
)
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.schemas import (
    QueryMemoryCandidateResponse,
    QueryMemoryCandidateReviewRequest,
    QueryMemoryEmbeddingBackfillResponse,
    QueryMemoryReviewFilter,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["query memory"])

DEFAULT_QUERY_MEMORY_REVIEW_LIMIT = 100
MAX_QUERY_MEMORY_REVIEW_LIMIT = 500


def to_query_memory_candidate_response(
    candidate: QueryMemoryCandidate,
) -> QueryMemoryCandidateResponse:
    """Convert a query memory candidate ORM model into a review response."""

    feedback_summary = build_query_memory_feedback_summary(candidate)
    return QueryMemoryCandidateResponse(
        id=candidate.id,
        workspace_id=candidate.workspace_id,
        database_connection_id=candidate.database_connection_id,
        user_id=candidate.user_id,
        chat_session_id=candidate.chat_session_id,
        user_message_id=candidate.user_message_id,
        assistant_message_id=candidate.assistant_message_id,
        status=candidate.status,
        question=candidate.question,
        sql=candidate.sql,
        sql_hash=candidate.sql_hash,
        answer=candidate.answer,
        database_provider_type=candidate.database_provider_type,
        schema_hash=candidate.schema_hash,
        confidence=candidate.confidence,
        generation_metadata=candidate.generation_metadata_json,
        execution_metadata=candidate.execution_metadata_json,
        review_metadata=build_query_memory_review_metadata(
            candidate,
            feedback_summary=feedback_summary,
        ),
        feedback_summary=feedback_summary,
        embedding_status=(
            candidate.embedding.status.value if candidate.embedding is not None else None
        ),
        embedding_error_code=(
            candidate.embedding.error_code if candidate.embedding is not None else None
        ),
        created_at=candidate.created_at,
        updated_at=candidate.updated_at,
    )


def build_query_memory_feedback_summary(
    candidate: QueryMemoryCandidate,
) -> dict[str, object]:
    """Build a secretless feedback summary for memory review."""

    if candidate.assistant_message is None:
        return _empty_feedback_summary()

    feedback_entries = list(candidate.assistant_message.feedback)
    if not feedback_entries:
        return _empty_feedback_summary()

    latest_feedback = max(feedback_entries, key=lambda feedback: feedback.updated_at)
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


def filter_query_memory_review_queue(
    candidates: list[QueryMemoryCandidateResponse],
    review_filter: QueryMemoryReviewFilter | None,
) -> list[QueryMemoryCandidateResponse]:
    """Filter query memory responses by computed review queue recommendation."""

    if review_filter is None or review_filter == QueryMemoryReviewFilter.ALL:
        return candidates

    return [
        candidate
        for candidate in candidates
        if query_memory_candidate_matches_review_filter(candidate, review_filter)
    ]


def query_memory_candidate_matches_review_filter(
    candidate: QueryMemoryCandidateResponse,
    review_filter: QueryMemoryReviewFilter,
) -> bool:
    """Return whether a candidate belongs in a computed review queue."""

    recommendation_status = query_memory_candidate_recommendation_status(candidate)
    if review_filter == QueryMemoryReviewFilter.APPROVAL_CANDIDATE:
        return recommendation_status == "approve_candidate"
    if review_filter == QueryMemoryReviewFilter.NEEDS_REVIEW:
        return recommendation_status == "needs_review"
    if review_filter == QueryMemoryReviewFilter.REJECTION_CANDIDATE:
        return recommendation_status == "reject_candidate"
    if review_filter == QueryMemoryReviewFilter.APPROVED_NEEDS_REVIEW:
        health_status = query_memory_candidate_health_status(candidate)
        needs_attention = recommendation_status in {
            "needs_review",
            "reject_candidate",
        } or health_status not in {"healthy", "unknown"}
        return candidate.status == QueryMemoryCandidateStatus.APPROVED and needs_attention
    return True


def query_memory_candidate_health_status(
    candidate: QueryMemoryCandidateResponse,
) -> str:
    """Extract the normalized health status from review metadata."""

    health = candidate.review_metadata.get("health")
    if not isinstance(health, dict):
        return "unknown"

    health_status = health.get("status")
    if not isinstance(health_status, str):
        return "unknown"
    return health_status


def query_memory_candidate_recommendation_status(
    candidate: QueryMemoryCandidateResponse,
) -> str:
    """Extract the normalized recommendation status from review metadata."""

    recommendation = candidate.review_metadata.get("recommendation")
    if not isinstance(recommendation, dict):
        return "needs_review"

    recommendation_status = recommendation.get("recommendation")
    if not isinstance(recommendation_status, str):
        return "needs_review"
    return recommendation_status


@router.get(
    "/{workspace_id}/query-memory/candidates",
    response_model=list[QueryMemoryCandidateResponse],
)
def list_query_memory_candidates_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    database_connection_id: Annotated[UUID | None, Query()] = None,
    candidate_status: Annotated[QueryMemoryCandidateStatus | None, Query(alias="status")] = None,
    review_filter: Annotated[QueryMemoryReviewFilter | None, Query()] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_QUERY_MEMORY_REVIEW_LIMIT),
    ] = DEFAULT_QUERY_MEMORY_REVIEW_LIMIT,
) -> list[QueryMemoryCandidateResponse]:
    """List query memory candidates for a workspace review queue."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    database_connection = None
    if database_connection_id is not None:
        database_connection = get_database_connection(session, workspace, database_connection_id)
        if database_connection is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Database connection was not found.",
            )

    candidates = list_query_memory_candidates(
        session,
        workspace,
        database_connection=database_connection,
        candidate_status=candidate_status,
        limit=limit,
    )
    responses = [to_query_memory_candidate_response(candidate) for candidate in candidates]
    return filter_query_memory_review_queue(responses, review_filter)


@router.post(
    "/{workspace_id}/query-memory/embeddings/backfill",
    response_model=QueryMemoryEmbeddingBackfillResponse,
)
def backfill_query_memory_embeddings_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    database_connection_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[
        int,
        Query(ge=1, le=MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT),
    ] = DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
) -> QueryMemoryEmbeddingBackfillResponse:
    """Retry missing or failed approved-memory embeddings in a workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    if database_connection_id is not None:
        database_connection = get_database_connection(session, workspace, database_connection_id)
        if database_connection is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Database connection was not found.",
            )

    result = backfill_query_memory_embeddings(
        session,
        workspace,
        settings,
        database_connection_id=database_connection_id,
        limit=limit,
    )
    create_audit_log(
        session,
        event_type="query_memory_embeddings.backfilled",
        user=current_user,
        workspace=workspace,
        metadata={
            "database_connection_id": (
                str(database_connection_id) if database_connection_id is not None else None
            ),
            "attempted": result.attempted,
            "embedded": result.embedded,
            "failed": result.failed,
            "limit": limit,
            "skipped": result.skipped,
        },
    )
    session.commit()
    return QueryMemoryEmbeddingBackfillResponse(
        attempted=result.attempted,
        embedded=result.embedded,
        failed=result.failed,
        skipped=result.skipped,
    )


@router.patch(
    "/{workspace_id}/query-memory/candidates/{candidate_id}",
    response_model=QueryMemoryCandidateResponse,
)
def review_query_memory_candidate_endpoint(
    workspace_id: UUID,
    candidate_id: UUID,
    payload: QueryMemoryCandidateReviewRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> QueryMemoryCandidateResponse:
    """Approve, reject, or reset a query memory candidate."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    candidate = get_query_memory_candidate(session, workspace, candidate_id)
    if candidate is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Query memory candidate was not found.",
        )

    update_query_memory_candidate_review(
        candidate,
        reviewer=current_user,
        status=payload.status,
        review_note=payload.review_note,
    )
    embedding = ensure_query_memory_embedding(session, candidate, settings)
    create_audit_log(
        session,
        event_type="query_memory_candidate.reviewed",
        user=current_user,
        workspace=workspace,
        metadata={
            "query_memory_candidate_id": str(candidate.id),
            "status": candidate.status.value,
            "embedding_status": embedding.status.value if embedding is not None else None,
        },
    )
    session.commit()
    session.refresh(candidate)
    return to_query_memory_candidate_response(candidate)
