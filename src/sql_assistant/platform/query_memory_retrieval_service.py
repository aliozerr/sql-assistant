from __future__ import annotations

from dataclasses import dataclass
from math import sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.embedding_service import (
    EmbeddingProviderError,
    create_embedding,
)
from sql_assistant.platform.models import (
    DatabaseConnection,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    QueryMemoryEmbedding,
    QueryMemoryEmbeddingStatus,
    Workspace,
)


@dataclass(frozen=True)
class QueryMemoryMatch:
    """Approved memory selected for SQL generation context."""

    candidate: QueryMemoryCandidate
    score: float
    schema_hash_matches: bool | None


@dataclass(frozen=True)
class QueryMemoryRetrievalResult:
    """Retrieval outcome and metadata for query memory lookup."""

    status: str
    matches: list[QueryMemoryMatch]
    top_k: int
    min_similarity: float
    strong_similarity: float
    fallback_reason: str | None


def retrieve_approved_query_memories(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    question: str,
    settings: Settings,
    schema_hash: str | None = None,
) -> QueryMemoryRetrievalResult:
    """Return approved query memories that are similar enough for prompt context."""

    eligible_embeddings = _list_eligible_embeddings(session, workspace, database_connection)
    if not eligible_embeddings:
        return _empty_result(settings, status="no_embedding", fallback_reason="no_embedding")

    try:
        query_embedding = create_embedding(settings, question).embedding
    except EmbeddingProviderError:
        status = "not_configured" if not settings.embedding_provider_type else "failed"
        return _empty_result(settings, status=status, fallback_reason=status)

    matches: list[QueryMemoryMatch] = []
    for embedding in eligible_embeddings:
        score = normalized_cosine_similarity(query_embedding, embedding.embedding_json)
        if score < settings.query_memory_min_similarity:
            continue
        candidate = embedding.query_memory_candidate
        matches.append(
            QueryMemoryMatch(
                candidate=candidate,
                score=score,
                schema_hash_matches=_schema_hash_matches(schema_hash, candidate.schema_hash),
            )
        )

    matches.sort(key=lambda match: match.score, reverse=True)
    matches = matches[: settings.query_memory_top_k]
    if not matches:
        return _empty_result(settings, status="no_match", fallback_reason="no_match")
    return QueryMemoryRetrievalResult(
        status="used",
        matches=matches,
        top_k=settings.query_memory_top_k,
        min_similarity=settings.query_memory_min_similarity,
        strong_similarity=settings.query_memory_strong_similarity,
        fallback_reason=None,
    )


def normalized_cosine_similarity(left: list[float], right: list[float]) -> float:
    """Return cosine similarity normalized to the 0.0-1.0 application range."""

    if not left or not right or len(left) != len(right):
        return 0.0
    left_norm = sqrt(sum(value * value for value in left))
    right_norm = sqrt(sum(value * value for value in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    cosine = sum(
        left_value * right_value
        for left_value, right_value in zip(left, right, strict=True)
    ) / (left_norm * right_norm)
    clamped_cosine = max(-1.0, min(1.0, cosine))
    return round((clamped_cosine + 1.0) / 2.0, 6)


def _list_eligible_embeddings(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
) -> list[QueryMemoryEmbedding]:
    statement = (
        select(QueryMemoryEmbedding)
        .join(QueryMemoryEmbedding.query_memory_candidate)
        .where(
            QueryMemoryEmbedding.workspace_id == workspace.id,
            QueryMemoryEmbedding.database_connection_id == database_connection.id,
            QueryMemoryEmbedding.status == QueryMemoryEmbeddingStatus.EMBEDDED,
            QueryMemoryCandidate.status == QueryMemoryCandidateStatus.APPROVED,
        )
    )
    return list(session.scalars(statement).all())


def _empty_result(
    settings: Settings,
    *,
    status: str,
    fallback_reason: str,
) -> QueryMemoryRetrievalResult:
    return QueryMemoryRetrievalResult(
        status=status,
        matches=[],
        top_k=settings.query_memory_top_k,
        min_similarity=settings.query_memory_min_similarity,
        strong_similarity=settings.query_memory_strong_similarity,
        fallback_reason=fallback_reason,
    )


def _schema_hash_matches(
    requested_schema_hash: str | None,
    candidate_schema_hash: str | None,
) -> bool | None:
    if not requested_schema_hash or not candidate_schema_hash:
        return None
    return requested_schema_hash == candidate_schema_hash
