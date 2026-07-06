from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.models import UsageEventStatus, UsageOperationType
from sql_assistant.platform.observability.metrics_service import get_workspace_metrics_summary
from sql_assistant.platform.observability.usage_event_service import create_usage_event
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_get_workspace_metrics_summary_aggregates_secretless_usage_events(
    session: Session,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=user, name="Other Analytics")
    sql_event = create_usage_event(
        session,
        workspace=workspace,
        model="llama-3.3-70b",
        operation_type=UsageOperationType.SQL_GENERATION,
        input_tokens=100,
        output_tokens=25,
        total_tokens=125,
        duration_ms=100,
        status=UsageEventStatus.SUCCEEDED,
        metadata={"provider_type": "groq"},
    )
    answer_event = create_usage_event(
        session,
        workspace=workspace,
        model="llama-3.3-70b",
        operation_type=UsageOperationType.ANSWER_SYNTHESIS,
        total_tokens=50,
        duration_ms=200,
        status=UsageEventStatus.FAILED,
        error_code="LLMClientError",
        metadata={"provider_type": "groq"},
    )
    embedding_event = create_usage_event(
        session,
        workspace=workspace,
        model="fake-deterministic",
        operation_type=UsageOperationType.EMBEDDING,
        status=UsageEventStatus.SKIPPED,
        error_code="not_configured",
        metadata={"provider_type": "fake"},
    )
    create_usage_event(
        session,
        workspace=other_workspace,
        operation_type=UsageOperationType.SQL_GENERATION,
        total_tokens=999,
        status=UsageEventStatus.SUCCEEDED,
    )
    sql_event.created_at = datetime(2026, 6, 6, tzinfo=UTC)
    answer_event.created_at = datetime(2026, 6, 7, tzinfo=UTC)
    embedding_event.created_at = datetime(2026, 6, 7, tzinfo=UTC)
    session.flush()

    summary = get_workspace_metrics_summary(session, workspace)

    assert summary.totals.event_count == 3
    assert summary.totals.succeeded_count == 1
    assert summary.totals.failed_count == 1
    assert summary.totals.skipped_count == 1
    assert summary.totals.success_rate == 0.3333
    assert summary.totals.average_duration_ms == 150.0
    assert summary.totals.p50_duration_ms == 150.0
    assert summary.totals.p95_duration_ms == 195.0
    assert summary.totals.input_tokens == 100
    assert summary.totals.output_tokens == 25
    assert summary.totals.total_tokens == 175
    assert [(count.name, count.count) for count in summary.status_counts] == [
        ("failed", 1),
        ("skipped", 1),
        ("succeeded", 1),
    ]
    assert [(count.name, count.count) for count in summary.operation_counts] == [
        ("answer_synthesis", 1),
        ("embedding", 1),
        ("sql_generation", 1),
    ]
    operation_summary_by_type = {
        item.operation_type: item for item in summary.operation_summaries
    }
    assert operation_summary_by_type["sql_generation"].p50_duration_ms == 100.0
    assert operation_summary_by_type["sql_generation"].p95_duration_ms == 100.0
    assert operation_summary_by_type["embedding"].p50_duration_ms is None
    assert operation_summary_by_type["embedding"].p95_duration_ms is None
    model_summary_keys = [
        (item.provider_type, item.model, item.event_count)
        for item in summary.model_summaries
    ]
    assert model_summary_keys == [
        ("groq", "llama-3.3-70b", 2),
        ("fake", "fake-deterministic", 1),
    ]
    assert summary.model_summaries[0].p50_duration_ms == 150.0
    assert summary.model_summaries[0].p95_duration_ms == 195.0
    assert [(item.date.isoformat(), item.event_count) for item in summary.daily_usage] == [
        ("2026-06-06", 1),
        ("2026-06-07", 2),
    ]
