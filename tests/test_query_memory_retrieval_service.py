from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

import sql_assistant.platform.memory.query_memory_retrieval_service as retrieval_service
from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.memory.embedding_service import create_fake_embedding
from sql_assistant.platform.memory.query_memory_embedding_service import (
    ensure_query_memory_embedding,
)
from sql_assistant.platform.memory.query_memory_retrieval_service import (
    normalized_cosine_similarity,
    retrieve_approved_query_memories,
)
from sql_assistant.platform.memory.query_memory_service import (
    maybe_create_query_memory_candidate,
    update_query_memory_candidate_review,
)
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.models import (
    ChatMessageRole,
    DatabaseConnection,
    DatabaseProviderType,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    User,
    Workspace,
    WorkspaceRole,
)
from sql_assistant.platform.workspace.chat_message_service import create_chat_message
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.session_service import create_chat_session


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_normalized_cosine_similarity_returns_application_score_range() -> None:
    assert normalized_cosine_similarity([1.0, 0.0], [1.0, 0.0]) == 1.0
    assert normalized_cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == 0.0
    assert normalized_cosine_similarity([1.0, 0.0], [0.0, 1.0]) == 0.5
    assert normalized_cosine_similarity([], [1.0]) == 0.0


def test_retrieve_approved_query_memories_returns_threshold_matches(
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        embedding_provider_type="fake",
        embedding_dimensions=4,
        query_memory_top_k=2,
        query_memory_min_similarity=0.70,
    )
    workspace, database_connection = _create_workspace_and_database(session, settings)
    question = "Show revenue by country"
    matching_candidate = _create_approved_memory(
        session,
        workspace,
        database_connection,
        question="Show revenue by country",
        schema_hash="schema-1",
        settings=settings,
    )
    weak_candidate = _create_approved_memory(
        session,
        workspace,
        database_connection,
        question="List employees",
        schema_hash="schema-2",
        settings=settings,
    )
    query_vector = create_fake_embedding(question, dimensions=4).embedding
    assert matching_candidate.embedding is not None
    assert weak_candidate.embedding is not None
    matching_candidate.embedding.embedding_json = query_vector
    weak_candidate.embedding.embedding_json = [-value for value in query_vector]

    result = retrieve_approved_query_memories(
        session,
        workspace,
        database_connection,
        question,
        settings,
        schema_hash="schema-1",
    )

    assert result.status == "used"
    assert result.backend == "json_python"
    assert result.fallback_reason is None
    assert [match.candidate.id for match in result.matches] == [matching_candidate.id]
    assert result.matches[0].score == 1.0
    assert result.matches[0].schema_hash_matches is True


def test_retrieve_approved_query_memories_excludes_unapproved_and_wrong_scope(
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        embedding_provider_type="fake",
        embedding_dimensions=4,
    )
    workspace, database_connection = _create_workspace_and_database(session, settings)
    other_workspace, other_database_connection = _create_workspace_and_database(
        session,
        settings,
        email="other@example.com",
        workspace_name="Other Analytics",
        database_name="Other Northwind",
    )
    alternate_database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Alternate",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="alternate.sqlite",
    )
    question = "Show revenue by country"
    query_vector = create_fake_embedding(question, dimensions=4).embedding
    approved_candidate = _create_approved_memory(
        session,
        workspace,
        database_connection,
        question=question,
        settings=settings,
    )
    candidate_memory = _create_candidate_memory(
        session,
        workspace,
        database_connection,
        question="Show revenue by city",
        settings=settings,
    )
    rejected_candidate = _create_approved_memory(
        session,
        workspace,
        database_connection,
        question="Show revenue by product",
        settings=settings,
        review_status=QueryMemoryCandidateStatus.REJECTED,
    )
    other_workspace_candidate = _create_approved_memory(
        session,
        other_workspace,
        other_database_connection,
        question=question,
        settings=settings,
    )
    other_database_candidate = _create_approved_memory(
        session,
        workspace,
        alternate_database_connection,
        question=question,
        settings=settings,
    )
    for memory in [
        approved_candidate,
        candidate_memory,
        rejected_candidate,
        other_workspace_candidate,
        other_database_candidate,
    ]:
        if memory.embedding is not None:
            memory.embedding.embedding_json = query_vector

    result = retrieve_approved_query_memories(
        session,
        workspace,
        database_connection,
        question,
        settings,
    )

    assert result.status == "used"
    assert result.backend == "json_python"
    assert [match.candidate.id for match in result.matches] == [approved_candidate.id]


def test_retrieve_approved_query_memories_reports_missing_provider(
    session: Session,
) -> None:
    embedding_settings = Settings(
        fernet_key="test-fernet-key",
        embedding_provider_type="fake",
        embedding_dimensions=4,
    )
    workspace, database_connection = _create_workspace_and_database(
        session,
        embedding_settings,
    )
    _create_approved_memory(
        session,
        workspace,
        database_connection,
        question="Show revenue by country",
        settings=embedding_settings,
    )

    result = retrieve_approved_query_memories(
        session,
        workspace,
        database_connection,
        "Show revenue by country",
        Settings(embedding_provider_type=None),
    )

    assert result.status == "not_configured"
    assert result.backend == "json_python"
    assert result.matches == []
    assert result.fallback_reason == "not_configured"


def test_retrieve_approved_query_memories_reports_no_embedding(
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", embedding_provider_type="fake")
    workspace, database_connection = _create_workspace_and_database(session, settings)

    result = retrieve_approved_query_memories(
        session,
        workspace,
        database_connection,
        "Show revenue by country",
        settings,
    )

    assert result.status == "no_embedding"
    assert result.backend == "json_python"
    assert result.matches == []
    assert result.fallback_reason == "no_embedding"


def test_retrieve_approved_query_memories_falls_back_when_pgvector_has_no_rows(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        embedding_provider_type="fake",
        embedding_dimensions=4,
    )
    workspace, database_connection = _create_workspace_and_database(session, settings)
    question = "Show revenue by country"
    candidate = _create_approved_memory(
        session,
        workspace,
        database_connection,
        question=question,
        settings=settings,
    )
    query_vector = create_fake_embedding(question, dimensions=4).embedding
    assert candidate.embedding is not None
    candidate.embedding.embedding_json = query_vector

    monkeypatch.setattr(retrieval_service, "_is_postgresql_session", lambda _: True)
    monkeypatch.setattr(retrieval_service, "_retrieve_with_pgvector", lambda *_args: None)

    result = retrieve_approved_query_memories(
        session,
        workspace,
        database_connection,
        question,
        settings,
    )

    assert result.status == "used"
    assert result.backend == "json_python"
    assert result.fallback_reason == "pgvector_unavailable"
    assert [match.candidate.id for match in result.matches] == [candidate.id]


def _create_workspace_and_database(
    session: Session,
    settings: Settings,
    *,
    email: str = "ada@example.com",
    workspace_name: str = "Ada Analytics",
    database_name: str = "Northwind",
) -> tuple[Workspace, DatabaseConnection]:
    user = create_user(session, email=email, password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name=workspace_name)
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name=database_name,
        provider_type=DatabaseProviderType.SQLITE,
        database_name=f"{database_name.lower().replace(' ', '_')}.sqlite",
    )
    return workspace, database_connection


def _create_approved_memory(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    *,
    question: str,
    settings: Settings,
    schema_hash: str | None = None,
    review_status: QueryMemoryCandidateStatus = QueryMemoryCandidateStatus.APPROVED,
) -> QueryMemoryCandidate:
    candidate = _create_candidate_memory(
        session,
        workspace,
        database_connection,
        question=question,
        settings=settings,
        schema_hash=schema_hash,
    )
    update_query_memory_candidate_review(
        candidate,
        reviewer=_workspace_owner(workspace),
        status=QueryMemoryCandidateStatus.APPROVED,
    )
    embedding = ensure_query_memory_embedding(session, candidate, settings)
    assert embedding is not None
    if review_status != QueryMemoryCandidateStatus.APPROVED:
        update_query_memory_candidate_review(
            candidate,
            reviewer=_workspace_owner(workspace),
            status=review_status,
        )
    return candidate


def _create_candidate_memory(
    session: Session,
    workspace: Workspace,
    database_connection: DatabaseConnection,
    *,
    question: str,
    settings: Settings,
    schema_hash: str | None = None,
) -> QueryMemoryCandidate:
    user = _workspace_owner(workspace)
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        question,
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Answer",
        role=ChatMessageRole.ASSISTANT,
    )
    candidate = maybe_create_query_memory_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        user_message=user_message,
        assistant_message=assistant_message,
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "schema_hash": schema_hash,
            "sql_generation": {
                "sql": "SELECT country, SUM(revenue) FROM orders GROUP BY country",
                "sql_hash": f"sql-hash-{question}",
                "confidence": 0.82,
                "explanation": "Aggregates revenue by country.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {"columns": ["country", "revenue"], "row_count": 1},
        },
    )
    assert candidate is not None
    return candidate


def _workspace_owner(workspace: Workspace) -> User:
    for member in workspace.members:
        if member.role == WorkspaceRole.OWNER:
            return member.user
    raise AssertionError("Workspace owner membership was not created.")
