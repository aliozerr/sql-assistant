from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.metadata.llm_provider_service import create_llm_provider_connection
from sql_assistant.platform.models import (
    DatabaseProviderType,
    LLMProviderType,
    UsageEventStatus,
    UsageOperationType,
)
from sql_assistant.platform.observability.usage_event_service import (
    create_usage_event,
    list_usage_events_for_workspace,
)
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.session_service import create_chat_session


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_create_usage_event_stores_secretless_operation_metrics(session: Session) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Metrics")
    llm_connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Groq",
        provider_type=LLMProviderType.GROQ,
        api_key="sk-test-secret",
        default_model="llama-3.3-70b",
    )
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Northwind",
        provider_type=DatabaseProviderType.SQLITE,
        database_name="northwind.db",
    )

    usage_event = create_usage_event(
        session,
        workspace=workspace,
        user=user,
        chat_session=chat_session,
        llm_provider_connection=llm_connection,
        database_connection=database_connection,
        model="llama-3.3-70b",
        operation_type=UsageOperationType.SQL_GENERATION,
        input_tokens=820,
        output_tokens=140,
        total_tokens=960,
        duration_ms=438,
        status=UsageEventStatus.SUCCEEDED,
        metadata={"provider_type": LLMProviderType.GROQ.value},
    )

    session.flush()

    assert usage_event.workspace == workspace
    assert usage_event.user == user
    assert usage_event.chat_session == chat_session
    assert usage_event.llm_provider_connection == llm_connection
    assert usage_event.database_connection == database_connection
    assert usage_event.model == "llama-3.3-70b"
    assert usage_event.operation_type == UsageOperationType.SQL_GENERATION
    assert usage_event.input_tokens == 820
    assert usage_event.output_tokens == 140
    assert usage_event.total_tokens == 960
    assert usage_event.duration_ms == 438
    assert usage_event.status == UsageEventStatus.SUCCEEDED
    assert usage_event.error_code is None
    assert usage_event.metadata_json == {"provider_type": "groq"}
    assert "sk-test-secret" not in str(usage_event.metadata_json)


def test_create_usage_event_keeps_unknown_usage_values_null(session: Session) -> None:
    user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Grace Analytics")

    usage_event = create_usage_event(
        session,
        workspace=workspace,
        operation_type=UsageOperationType.VISUALIZATION_PLANNER,
        status=UsageEventStatus.FAILED,
        error_code="provider_rate_limited",
    )

    assert usage_event.input_tokens is None
    assert usage_event.output_tokens is None
    assert usage_event.total_tokens is None
    assert usage_event.duration_ms is None
    assert usage_event.metadata_json == {}


def test_create_usage_event_redacts_secret_metadata(session: Session) -> None:
    user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Grace Analytics")

    usage_event = create_usage_event(
        session,
        workspace=workspace,
        operation_type=UsageOperationType.SQL_GENERATION,
        status=UsageEventStatus.FAILED,
        metadata={
            "provider_type": "groq",
            "access_token": "secret-token",
            "result": [{"password": "database-secret", "total_tokens": 12}],
        },
    )

    assert usage_event.metadata_json == {
        "provider_type": "groq",
        "access_token": "[redacted]",
        "result": [{"password": "[redacted]", "total_tokens": 12}],
    }


def test_list_usage_events_for_workspace_returns_newest_events_only(session: Session) -> None:
    user = create_user(session, email="marie@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Marie Analytics")
    other_workspace = create_workspace(session, owner=user, name="Other Analytics")
    first_event = create_usage_event(
        session,
        workspace=workspace,
        operation_type=UsageOperationType.SQL_GENERATION,
        status=UsageEventStatus.SUCCEEDED,
    )
    second_event = create_usage_event(
        session,
        workspace=workspace,
        operation_type=UsageOperationType.ANSWER_SYNTHESIS,
        status=UsageEventStatus.SUCCEEDED,
    )
    create_usage_event(
        session,
        workspace=other_workspace,
        operation_type=UsageOperationType.EMBEDDING,
        status=UsageEventStatus.SKIPPED,
    )
    session.flush()

    usage_events = list_usage_events_for_workspace(session, workspace)

    assert usage_events == [second_event, first_event]
