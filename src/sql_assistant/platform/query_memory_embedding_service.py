from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.embedding_service import (
    EmbeddingProviderError,
    create_embedding,
)
from sql_assistant.platform.models import (
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    QueryMemoryEmbedding,
    QueryMemoryEmbeddingStatus,
)


def build_query_memory_embedding_text(candidate: QueryMemoryCandidate) -> str:
    """Build stable text used for query memory embedding."""

    return "\n".join(
        [
            f"Question: {candidate.question}",
            f"SQL: {candidate.sql}",
            f"Explanation: {_generation_explanation(candidate)}",
            f"Dialect: {candidate.database_provider_type.value}",
            f"Schema hash: {candidate.schema_hash or 'none'}",
        ]
    )


def get_query_memory_embedding(
    session: Session,
    candidate: QueryMemoryCandidate,
) -> QueryMemoryEmbedding | None:
    """Return the embedding record for a query memory candidate."""

    statement = select(QueryMemoryEmbedding).where(
        QueryMemoryEmbedding.query_memory_candidate_id == candidate.id
    )
    return session.scalar(statement)


def ensure_query_memory_embedding(
    session: Session,
    candidate: QueryMemoryCandidate,
    settings: Settings,
) -> QueryMemoryEmbedding | None:
    """Create or update an embedding record for an approved query memory."""

    if candidate.status != QueryMemoryCandidateStatus.APPROVED:
        return None

    embedding_text = build_query_memory_embedding_text(candidate)
    embedding = get_query_memory_embedding(session, candidate)
    if embedding is None:
        embedding = QueryMemoryEmbedding(
            workspace=candidate.workspace,
            database_connection=candidate.database_connection,
            query_memory_candidate=candidate,
            embedding_text=embedding_text,
            embedding_json=[],
            status=QueryMemoryEmbeddingStatus.PENDING,
        )
        session.add(embedding)

    embedding.embedding_text = embedding_text
    try:
        result = create_embedding(settings, embedding_text)
    except EmbeddingProviderError as error:
        embedding.embedding_json = []
        embedding.embedding_provider_type = settings.embedding_provider_type
        embedding.embedding_model = settings.embedding_model
        embedding.embedding_dimensions = settings.embedding_dimensions
        embedding.status = QueryMemoryEmbeddingStatus.FAILED
        embedding.error_code = error.__class__.__name__
    else:
        embedding.embedding_json = result.embedding
        embedding.embedding_provider_type = result.provider_type
        embedding.embedding_model = result.model
        embedding.embedding_dimensions = result.dimensions
        embedding.status = QueryMemoryEmbeddingStatus.EMBEDDED
        embedding.error_code = None

    session.flush()
    return embedding


def _generation_explanation(candidate: QueryMemoryCandidate) -> str:
    explanation = candidate.generation_metadata_json.get("explanation")
    return explanation if isinstance(explanation, str) and explanation else "none"
