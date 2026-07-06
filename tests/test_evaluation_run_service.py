from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.observability.evaluation_run_service import (
    create_evaluation_run,
    list_evaluation_runs_for_workspace,
)
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_create_evaluation_run_stores_secretless_workspace_report(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    evaluation_run = create_evaluation_run(
        session,
        workspace=workspace,
        name="Local benchmark",
        benchmark_type="local_fixture",
        dataset_name="built_in_northwind",
        provider_type="fake",
        model="fake-deterministic",
        status="succeeded",
        summary={"retrieval": {"hit_rate": 1.0}},
        report={"summary": {"retrieval": {"hit_rate": 1.0}}},
    )
    session.flush()

    assert evaluation_run.workspace == workspace
    assert evaluation_run.benchmark_type == "local_fixture"
    assert evaluation_run.dataset_name == "built_in_northwind"
    assert evaluation_run.provider_type == "fake"
    assert evaluation_run.model == "fake-deterministic"
    assert evaluation_run.idempotency_key is None
    assert evaluation_run.status == "succeeded"
    assert evaluation_run.summary_json == {"retrieval": {"hit_rate": 1.0}}
    assert "api_key" not in str(evaluation_run.report_json)


def test_create_evaluation_run_updates_existing_idempotent_run(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    first_run = create_evaluation_run(
        session,
        workspace=workspace,
        name="Local benchmark",
        benchmark_type="local_fixture",
        dataset_name="built_in_northwind",
        status="warning",
        summary={"status": "warning"},
        report={"status": "warning"},
        idempotency_key="local:benchmark",
    )
    session.flush()

    second_run = create_evaluation_run(
        session,
        workspace=workspace,
        name="Local benchmark retry",
        benchmark_type="local_fixture",
        dataset_name="built_in_northwind",
        status="succeeded",
        summary={"status": "succeeded"},
        report={"status": "succeeded"},
        idempotency_key=" local:benchmark ",
    )
    session.flush()

    runs = list_evaluation_runs_for_workspace(session, workspace)
    assert [run.id for run in runs] == [first_run.id]
    assert second_run.id == first_run.id
    assert runs[0].name == "Local benchmark retry"
    assert runs[0].status == "succeeded"
    assert runs[0].summary_json == {"status": "succeeded"}


def test_list_evaluation_runs_for_workspace_returns_newest_only(session: Session) -> None:
    user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Grace Analytics")
    other_workspace = create_workspace(session, owner=user, name="Other Analytics")
    first_run = create_evaluation_run(
        session,
        workspace=workspace,
        name="First",
        benchmark_type="local_fixture",
        dataset_name="built_in_northwind",
        status="succeeded",
        summary={},
        report={},
    )
    second_run = create_evaluation_run(
        session,
        workspace=workspace,
        name="Second",
        benchmark_type="local_fixture",
        dataset_name="built_in_northwind",
        status="warning",
        summary={},
        report={},
    )
    create_evaluation_run(
        session,
        workspace=other_workspace,
        name="Other",
        benchmark_type="local_fixture",
        dataset_name="built_in_northwind",
        status="succeeded",
        summary={},
        report={},
    )
    session.flush()

    runs = list_evaluation_runs_for_workspace(session, workspace)

    assert [run.id for run in runs] == [second_run.id, first_run.id]
