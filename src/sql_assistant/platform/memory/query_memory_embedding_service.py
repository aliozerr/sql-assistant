from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.memory.embedding_service import (
    EmbeddingProviderError,
    create_embedding,
    embedding_provider_uses_network,
)
from sql_assistant.platform.models import (
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    QueryMemoryEmbedding,
    QueryMemoryEmbeddingStatus,
    Workspace,
)
from sql_assistant.platform.observability.abuse_guard_service import normalize_bounded_limit

DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT = 50
MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT = 200


@dataclass(frozen=True)
class QueryMemoryEmbeddingBackfillResult:
    """Counts produced by a query memory embedding backfill run."""

    attempted: int
    embedded: int
    failed: int
    skipped: int


@dataclass(frozen=True)
class _PreservedEmbeddingState:
    """Existing usable embedding values kept when a refresh attempt fails."""

    embedding_text: str
    embedding_json: list[float]
    embedding_provider_type: str | None
    embedding_model: str | None
    embedding_dimensions: int | None
    status: QueryMemoryEmbeddingStatus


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
    if (
        embedding_provider_uses_network(settings)
        and not candidate.workspace.query_memory_embedding_sharing_enabled
    ):
        return None

    embedding_text = build_query_memory_embedding_text(candidate)
    embedding = get_query_memory_embedding(session, candidate)
    is_new_embedding = embedding is None
    if embedding is None:
        embedding = QueryMemoryEmbedding(
            workspace_id=candidate.workspace_id,
            database_connection_id=candidate.database_connection_id,
            query_memory_candidate_id=candidate.id,
            embedding_text=embedding_text,
            embedding_json=[],
            status=QueryMemoryEmbeddingStatus.PENDING,
        )

    if (
        embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED
        and is_query_memory_embedding_current(embedding, embedding_text, settings)
    ):
        store_query_memory_embedding_vector(session, embedding)
        return embedding

    preserved_state = _preserve_existing_embedding_state(embedding)
    embedding.embedding_text = embedding_text
    try:
        result = create_embedding(settings, embedding_text)
    except EmbeddingProviderError as error:
        if preserved_state is not None:
            _restore_preserved_embedding_state(embedding, preserved_state)
        else:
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

    if is_new_embedding:
        try:
            with session.begin_nested():
                session.add(embedding)
                session.flush()
        except IntegrityError:
            return get_query_memory_embedding(session, candidate)
    else:
        session.flush()
    if embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED:
        store_query_memory_embedding_vector(session, embedding)
    return embedding


def backfill_query_memory_embeddings(
    session: Session,
    workspace: Workspace,
    settings: Settings,
    *,
    database_connection_id: UUID | None = None,
    limit: int = DEFAULT_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
) -> QueryMemoryEmbeddingBackfillResult:
    """Retry missing or failed embeddings for approved query memories."""

    normalized_limit = _normalize_backfill_limit(limit)
    statement = select(QueryMemoryCandidate).where(
        QueryMemoryCandidate.workspace_id == workspace.id,
        QueryMemoryCandidate.status == QueryMemoryCandidateStatus.APPROVED,
    )
    if database_connection_id is not None:
        statement = statement.where(
            QueryMemoryCandidate.database_connection_id == database_connection_id
        )
    statement = statement.order_by(
        QueryMemoryCandidate.created_at.asc(),
        QueryMemoryCandidate.id.asc(),
    ).limit(normalized_limit)

    candidates = list(session.scalars(statement).all())
    attempted = 0
    embedded = 0
    failed = 0
    skipped = 0
    for candidate in candidates:
        current_embedding = get_query_memory_embedding(session, candidate)
        if (
            current_embedding is not None
            and current_embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED
            and is_query_memory_embedding_current(
                current_embedding,
                build_query_memory_embedding_text(candidate),
                settings,
            )
            and is_query_memory_embedding_vector_stored(session, current_embedding)
        ):
            skipped += 1
            continue

        attempted += 1
        embedding = ensure_query_memory_embedding(session, candidate, settings)
        if embedding is not None and embedding.status == QueryMemoryEmbeddingStatus.EMBEDDED:
            embedded += 1
        else:
            failed += 1

    return QueryMemoryEmbeddingBackfillResult(
        attempted=attempted,
        embedded=embedded,
        failed=failed,
        skipped=skipped,
    )


def _normalize_backfill_limit(limit: int) -> int:
    return normalize_bounded_limit(
        limit,
        max_limit=MAX_QUERY_MEMORY_EMBEDDING_BACKFILL_LIMIT,
    )


def store_query_memory_embedding_vector(
    session: Session,
    embedding: QueryMemoryEmbedding,
) -> None:
    """Store the embedding in pgvector when the current database supports it."""

    if (
        not _is_postgresql_session(session)
        or not embedding.embedding_json
        or not _pgvector_storage_available(session)
    ):
        return

    try:
        session.execute(
            text(
                "UPDATE query_memory_embeddings "
                "SET embedding_vector = CAST(:embedding_vector AS vector) "
                "WHERE id = :embedding_id"
            ),
            {
                "embedding_vector": _format_pgvector_literal(embedding.embedding_json),
                "embedding_id": embedding.id,
            },
        )
    except SQLAlchemyError:
        return


def is_query_memory_embedding_vector_stored(
    session: Session,
    embedding: QueryMemoryEmbedding,
) -> bool:
    """Return whether vector storage is present for an embedding when applicable."""

    if not _is_postgresql_session(session):
        return True
    if not _pgvector_storage_available(session):
        return False

    try:
        return bool(
            session.scalar(
                text(
                    "SELECT embedding_vector IS NOT NULL "
                    "FROM query_memory_embeddings "
                    "WHERE id = :embedding_id"
                ),
                {"embedding_id": embedding.id},
            )
        )
    except SQLAlchemyError:
        return False


def is_query_memory_embedding_current(
    embedding: QueryMemoryEmbedding,
    embedding_text: str,
    settings: Settings,
) -> bool:
    """Return whether an embedding record matches the current provider config."""

    return (
        embedding.embedding_text == embedding_text
        and bool(embedding.embedding_json)
        and embedding.embedding_provider_type == settings.embedding_provider_type
        and embedding.embedding_model == _expected_embedding_model(settings)
        and embedding.embedding_dimensions == settings.embedding_dimensions
    )


def _expected_embedding_model(settings: Settings) -> str:
    if settings.embedding_provider_type == "fake":
        return "fake-deterministic"
    return settings.embedding_model


def _preserve_existing_embedding_state(
    embedding: QueryMemoryEmbedding,
) -> _PreservedEmbeddingState | None:
    if embedding.status != QueryMemoryEmbeddingStatus.EMBEDDED or not embedding.embedding_json:
        return None
    return _PreservedEmbeddingState(
        embedding_text=embedding.embedding_text,
        embedding_json=list(embedding.embedding_json),
        embedding_provider_type=embedding.embedding_provider_type,
        embedding_model=embedding.embedding_model,
        embedding_dimensions=embedding.embedding_dimensions,
        status=embedding.status,
    )


def _restore_preserved_embedding_state(
    embedding: QueryMemoryEmbedding,
    preserved_state: _PreservedEmbeddingState,
) -> None:
    embedding.embedding_text = preserved_state.embedding_text
    embedding.embedding_json = preserved_state.embedding_json
    embedding.embedding_provider_type = preserved_state.embedding_provider_type
    embedding.embedding_model = preserved_state.embedding_model
    embedding.embedding_dimensions = preserved_state.embedding_dimensions
    embedding.status = preserved_state.status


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


def _generation_explanation(candidate: QueryMemoryCandidate) -> str:
    explanation = candidate.generation_metadata_json.get("explanation")
    return explanation if isinstance(explanation, str) and explanation else "none"
