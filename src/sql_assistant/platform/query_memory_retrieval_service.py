from __future__ import annotations

from dataclasses import dataclass
from math import sqrt

from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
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
    backend: str


def retrieve_approved_query_memories(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    question: str,
    settings: Settings,
    schema_hash: str | None = None,
) -> QueryMemoryRetrievalResult:
    """Return approved query memories that are similar enough for prompt context."""

    if not _has_eligible_embeddings(session, workspace, database_connection):
        return _empty_result(settings, status="no_embedding", fallback_reason="no_embedding")

    try:
        query_embedding = create_embedding(settings, question).embedding
    except EmbeddingProviderError:
        status = "not_configured" if not settings.embedding_provider_type else "failed"
        return _empty_result(settings, status=status, fallback_reason=status)

    if _is_postgresql_session(session):
        pgvector_result = _retrieve_with_pgvector(
            session,
            workspace,
            database_connection,
            query_embedding,
            settings,
            schema_hash,
        )
        if pgvector_result is not None:
            return pgvector_result

    eligible_embeddings = _list_eligible_embeddings(session, workspace, database_connection)
    return _retrieve_with_json_embeddings(
        eligible_embeddings,
        query_embedding,
        settings,
        schema_hash,
        fallback_reason="pgvector_unavailable" if _is_postgresql_session(session) else None,
    )


def _retrieve_with_json_embeddings(
    eligible_embeddings: list[QueryMemoryEmbedding],
    query_embedding: list[float],
    settings: Settings,
    schema_hash: str | None,
    *,
    fallback_reason: str | None = None,
) -> QueryMemoryRetrievalResult:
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
        return _empty_result(
            settings,
            status="no_match",
            fallback_reason=fallback_reason or "no_match",
            backend="json_python",
        )
    return QueryMemoryRetrievalResult(
        status="used",
        matches=matches,
        top_k=settings.query_memory_top_k,
        min_similarity=settings.query_memory_min_similarity,
        strong_similarity=settings.query_memory_strong_similarity,
        fallback_reason=fallback_reason,
        backend="json_python",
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


def _has_eligible_embeddings(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
) -> bool:
    statement = (
        select(QueryMemoryEmbedding.id)
        .join(QueryMemoryEmbedding.query_memory_candidate)
        .where(
            QueryMemoryEmbedding.workspace_id == workspace.id,
            QueryMemoryEmbedding.database_connection_id == database_connection.id,
            QueryMemoryEmbedding.status == QueryMemoryEmbeddingStatus.EMBEDDED,
            QueryMemoryCandidate.status == QueryMemoryCandidateStatus.APPROVED,
        )
        .limit(1)
    )
    return session.scalar(statement) is not None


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


def _retrieve_with_pgvector(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    query_embedding: list[float],
    settings: Settings,
    schema_hash: str | None,
) -> QueryMemoryRetrievalResult | None:
    if not _pgvector_storage_available(session):
        return None

    vector_literal = _format_pgvector_literal(query_embedding)
    try:
        rows = list(
            session.execute(
                text(
                    "SELECT qme.query_memory_candidate_id, "
                    "       qme.embedding_vector <=> CAST(:query_vector AS vector) AS distance "
                    "FROM query_memory_embeddings AS qme "
                    "JOIN query_memory_candidates AS qmc "
                    "  ON qmc.id = qme.query_memory_candidate_id "
                    "WHERE qme.workspace_id = :workspace_id "
                    "  AND qme.database_connection_id = :database_connection_id "
                    "  AND qme.status = 'embedded' "
                    "  AND qme.embedding_vector IS NOT NULL "
                    "  AND qmc.status = 'approved' "
                    "ORDER BY qme.embedding_vector <=> CAST(:query_vector AS vector) "
                    "LIMIT :top_k"
                ),
                {
                    "query_vector": vector_literal,
                    "workspace_id": workspace.id,
                    "database_connection_id": database_connection.id,
                    "top_k": settings.query_memory_top_k,
                },
            ).mappings()
        )
    except SQLAlchemyError:
        return None

    if not rows:
        return _empty_result(
            settings,
            status="no_embedding",
            fallback_reason="no_vector_embedding",
            backend="pgvector",
        )

    candidate_ids = [row["query_memory_candidate_id"] for row in rows]
    candidates = {
        candidate.id: candidate
        for candidate in session.scalars(
            select(QueryMemoryCandidate).where(QueryMemoryCandidate.id.in_(candidate_ids))
        )
    }
    matches: list[QueryMemoryMatch] = []
    for row in rows:
        candidate = candidates.get(row["query_memory_candidate_id"])
        if candidate is None:
            continue
        score = _normalized_cosine_distance_score(float(row["distance"]))
        if score < settings.query_memory_min_similarity:
            continue
        matches.append(
            QueryMemoryMatch(
                candidate=candidate,
                score=score,
                schema_hash_matches=_schema_hash_matches(schema_hash, candidate.schema_hash),
            )
        )

    if not matches:
        return _empty_result(
            settings,
            status="no_match",
            fallback_reason="no_match",
            backend="pgvector",
        )
    return QueryMemoryRetrievalResult(
        status="used",
        matches=matches,
        top_k=settings.query_memory_top_k,
        min_similarity=settings.query_memory_min_similarity,
        strong_similarity=settings.query_memory_strong_similarity,
        fallback_reason=None,
        backend="pgvector",
    )


def _empty_result(
    settings: Settings,
    *,
    status: str,
    fallback_reason: str,
    backend: str = "json_python",
) -> QueryMemoryRetrievalResult:
    return QueryMemoryRetrievalResult(
        status=status,
        matches=[],
        top_k=settings.query_memory_top_k,
        min_similarity=settings.query_memory_min_similarity,
        strong_similarity=settings.query_memory_strong_similarity,
        fallback_reason=fallback_reason,
        backend=backend,
    )


def _schema_hash_matches(
    requested_schema_hash: str | None,
    candidate_schema_hash: str | None,
) -> bool | None:
    if not requested_schema_hash or not candidate_schema_hash:
        return None
    return requested_schema_hash == candidate_schema_hash


def _normalized_cosine_distance_score(distance: float) -> float:
    cosine = 1.0 - distance
    clamped_cosine = max(-1.0, min(1.0, cosine))
    return round((clamped_cosine + 1.0) / 2.0, 6)


def _is_postgresql_session(session: Session) -> bool:
    bind = session.get_bind()
    return bind.dialect.name == "postgresql"


def _pgvector_storage_available(session: Session) -> bool:
    try:
        return bool(
            session.execute(
                text(
                    "SELECT 1 "
                    "FROM information_schema.columns "
                    "WHERE table_name = 'query_memory_embeddings' "
                    "  AND column_name = 'embedding_vector'"
                )
            ).first()
        )
    except SQLAlchemyError:
        return False


def _format_pgvector_literal(embedding: list[float]) -> str:
    return "[" + ",".join(format(float(value), ".12g") for value in embedding) + "]"
