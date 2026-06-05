from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ChatMessage,
    DatabaseConnection,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    User,
    Workspace,
)
from sql_assistant.platform.query_memory_recommendation_service import (
    compute_query_memory_review_recommendation,
    serialize_query_memory_review_recommendation,
)


def maybe_create_query_memory_candidate(
    session: Session,
    user: User,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    user_message: ChatMessage,
    assistant_message: ChatMessage,
    pipeline_metadata: dict[str, object],
) -> QueryMemoryCandidate | None:
    """Store a candidate memory when a chat query completed successfully."""

    if pipeline_metadata.get("query_pipeline_status") != "answered":
        return None
    if pipeline_metadata.get("sql_execution_status") != "succeeded":
        return None

    sql_generation = _metadata_dict(pipeline_metadata.get("sql_generation"))
    sql_validation = _metadata_dict(pipeline_metadata.get("sql_validation"))
    if sql_validation.get("is_valid") is not True:
        return None

    sql = sql_generation.get("sql")
    sql_hash = sql_generation.get("sql_hash")
    if not isinstance(sql, str) or not sql.strip():
        return None
    if not isinstance(sql_hash, str) or not sql_hash.strip():
        return None
    question_hash = hash_query_memory_question(user_message.content)
    if _query_memory_candidate_exists(
        session,
        workspace,
        database_connection,
        question_hash=question_hash,
        sql_hash=sql_hash,
    ):
        return None

    confidence = sql_generation.get("confidence")
    quality_judge = _metadata_dict(pipeline_metadata.get("quality_judge"))
    llm_judge = _metadata_dict(pipeline_metadata.get("llm_judge"))
    recommendation = compute_query_memory_review_recommendation(
        pipeline_metadata=pipeline_metadata,
    )
    candidate = QueryMemoryCandidate(
        workspace_id=workspace.id,
        database_connection_id=database_connection.id,
        user_id=user.id,
        chat_session_id=user_message.chat_session_id,
        user_message_id=user_message.id,
        assistant_message_id=assistant_message.id,
        status=QueryMemoryCandidateStatus.CANDIDATE,
        question=user_message.content,
        question_hash=question_hash,
        sql=sql.strip(),
        sql_hash=sql_hash,
        answer=assistant_message.content,
        database_provider_type=database_connection.provider_type,
        schema_hash=_optional_string(pipeline_metadata.get("schema_hash")),
        confidence=confidence if isinstance(confidence, int | float) else None,
        generation_metadata_json={
            "sql_hash": sql_hash,
            "confidence": confidence,
            "explanation": sql_generation.get("explanation"),
        },
        execution_metadata_json=_safe_execution_metadata(pipeline_metadata.get("sql_execution")),
        review_metadata_json={
            "recommendation": serialize_query_memory_review_recommendation(recommendation),
            "quality_judge": quality_judge,
            "llm_judge": llm_judge,
        },
    )
    try:
        with session.begin_nested():
            session.add(candidate)
            session.flush()
    except IntegrityError:
        return None
    return candidate


def hash_query_memory_question(question: str) -> str:
    """Return a stable hash for duplicate query memory candidate detection."""

    normalized_question = " ".join(question.strip().split()).casefold()
    return hashlib.sha256(normalized_question.encode("utf-8")).hexdigest()


def build_query_memory_review_metadata(
    candidate: QueryMemoryCandidate,
    *,
    feedback_summary: dict[str, object],
) -> dict[str, object]:
    """Return feedback-aware review metadata without changing candidate status."""

    review_metadata = _metadata_dict(candidate.review_metadata_json)
    quality_judge = _metadata_dict(review_metadata.get("quality_judge"))
    llm_judge = _metadata_dict(review_metadata.get("llm_judge"))
    recommendation = compute_query_memory_review_recommendation(
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "sql_execution_status": "succeeded",
            "sql_validation": {"is_valid": True},
            "quality_judge": quality_judge,
            "llm_judge": llm_judge,
        },
        feedback_summary=feedback_summary,
    )
    return {
        **review_metadata,
        "recommendation": serialize_query_memory_review_recommendation(recommendation),
    }


def list_query_memory_candidates(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection | None = None,
    candidate_status: QueryMemoryCandidateStatus | None = None,
) -> list[QueryMemoryCandidate]:
    """Return query memory candidates for a workspace, newest first."""

    statement = select(QueryMemoryCandidate).where(
        QueryMemoryCandidate.workspace_id == workspace.id
    )
    if database_connection is not None:
        statement = statement.where(
            QueryMemoryCandidate.database_connection_id == database_connection.id
        )
    if candidate_status is not None:
        statement = statement.where(QueryMemoryCandidate.status == candidate_status)
    statement = statement.order_by(
        QueryMemoryCandidate.created_at.desc(),
        QueryMemoryCandidate.id.desc(),
    )
    return list(session.scalars(statement).all())


def get_query_memory_candidate(
    session: Session,
    workspace: Workspace,
    candidate_id: UUID,
) -> QueryMemoryCandidate | None:
    """Return a query memory candidate inside a workspace if it exists."""

    statement = select(QueryMemoryCandidate).where(
        QueryMemoryCandidate.workspace_id == workspace.id,
        QueryMemoryCandidate.id == candidate_id,
    )
    return session.scalar(statement)


def update_query_memory_candidate_review(
    candidate: QueryMemoryCandidate,
    reviewer: User,
    status: QueryMemoryCandidateStatus,
    review_note: str | None = None,
) -> QueryMemoryCandidate:
    """Update review status and metadata for a query memory candidate."""

    candidate.status = status
    review_metadata = _metadata_dict(candidate.review_metadata_json)
    recommendation = _metadata_dict(review_metadata.get("recommendation"))
    quality_judge = _metadata_dict(review_metadata.get("quality_judge"))
    llm_judge = _metadata_dict(review_metadata.get("llm_judge"))
    candidate.review_metadata_json = {
        "recommendation": recommendation,
        "quality_judge": quality_judge,
        "llm_judge": llm_judge,
        "reviewed_by_user_id": str(reviewer.id),
        "reviewed_at": datetime.now(UTC).isoformat(),
        "review_note": review_note,
    }
    return candidate


def _query_memory_candidate_exists(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    *,
    question_hash: str,
    sql_hash: str,
) -> bool:
    statement = select(QueryMemoryCandidate.id).where(
        QueryMemoryCandidate.workspace_id == workspace.id,
        QueryMemoryCandidate.database_connection_id == database_connection.id,
        QueryMemoryCandidate.question_hash == question_hash,
        QueryMemoryCandidate.sql_hash == sql_hash,
    )
    return session.scalar(statement) is not None


def _metadata_dict(value: object) -> dict[str, object]:
    if isinstance(value, dict):
        return value
    return {}


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _safe_execution_metadata(value: object) -> dict[str, object]:
    execution_metadata = _metadata_dict(value)
    return {
        "columns": execution_metadata.get("columns", []),
        "row_count": execution_metadata.get("row_count", 0),
        "row_limit": execution_metadata.get("row_limit"),
        "duration_ms": execution_metadata.get("duration_ms"),
        "timeout_seconds": execution_metadata.get("timeout_seconds"),
        "timeout_enforced": execution_metadata.get("timeout_enforced"),
    }
