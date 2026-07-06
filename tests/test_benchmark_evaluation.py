from __future__ import annotations

import json
from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.evaluation.benchmark import (
    main,
    run_local_benchmark,
    store_local_benchmark_report,
)
from sql_assistant.platform.models import MaintenanceRun, MaintenanceRunStatus
from sql_assistant.platform.observability.evaluation_run_service import (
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


def test_run_local_benchmark_returns_secretless_combined_report() -> None:
    report = run_local_benchmark(
        Settings(embedding_provider_type="fake", embedding_dimensions=4),
        min_similarity=0.0,
    )

    assert report["benchmark_type"] == "local_fixture"
    assert report["dataset_name"] == "built_in_northwind"
    assert report["provider_type"] == "fake"
    assert report["model"] == "fake-deterministic"
    assert report["status"] in {"succeeded", "warning", "failed"}
    summary = report["summary"]
    reports = report["reports"]
    assert isinstance(summary, dict)
    assert isinstance(reports, dict)
    assert set(summary) == {"retrieval", "recommendation", "llm_judge"}
    assert set(reports) == {"retrieval", "recommendation", "llm_judge"}
    serialized = json.dumps(report)
    assert "api_key" not in serialized
    assert "password" not in serialized


def test_store_local_benchmark_report_persists_workspace_run(session: Session) -> None:
    user = create_user(session, email="benchmark@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Benchmark Analytics")
    report = run_local_benchmark(
        Settings(embedding_provider_type="fake", embedding_dimensions=4),
        min_similarity=0.0,
    )

    stored_report = store_local_benchmark_report(
        session,
        workspace_id=workspace.id,
        name="Local benchmark",
        report=report,
    )

    runs = list_evaluation_runs_for_workspace(session, workspace)
    assert [run.id for run in runs] == [stored_report.evaluation_run_id]
    assert runs[0].benchmark_type == "local_fixture"
    assert runs[0].dataset_name == "built_in_northwind"
    assert runs[0].summary_json == report["summary"]
    assert runs[0].report_json["benchmark_type"] == "local_fixture"
    maintenance_run = session.get(MaintenanceRun, stored_report.maintenance_run_id)
    assert maintenance_run is not None
    assert maintenance_run.workspace_id == workspace.id
    assert maintenance_run.task_name == "local_benchmark"
    assert maintenance_run.status in {
        MaintenanceRunStatus.SUCCEEDED,
        MaintenanceRunStatus.FAILED,
    }
    assert maintenance_run.summary_json == {
        "benchmark_type": "local_fixture",
        "dataset_name": "built_in_northwind",
        "evaluation_run_id": str(stored_report.evaluation_run_id),
        "status": report["status"],
    }
    assert maintenance_run.metadata_json == {
        "benchmark_type": "local_fixture",
        "dataset_name": "built_in_northwind",
        "name": "Local benchmark",
    }


def test_store_local_benchmark_report_is_idempotent_for_same_logical_run(
    session: Session,
) -> None:
    user = create_user(session, email="benchmark@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Benchmark Analytics")
    report = run_local_benchmark(
        Settings(embedding_provider_type="fake", embedding_dimensions=4),
        min_similarity=0.0,
    )

    first_stored_report = store_local_benchmark_report(
        session,
        workspace_id=workspace.id,
        name="Local benchmark",
        report=report,
    )
    second_stored_report = store_local_benchmark_report(
        session,
        workspace_id=workspace.id,
        name="Local benchmark",
        report=report,
    )

    runs = list_evaluation_runs_for_workspace(session, workspace)
    assert [run.id for run in runs] == [first_stored_report.evaluation_run_id]
    assert second_stored_report.evaluation_run_id == first_stored_report.evaluation_run_id
    assert session.query(MaintenanceRun).count() == 2


def test_benchmark_cli_prints_json_report(capsys: pytest.CaptureFixture[str]) -> None:
    main(["--embedding-provider", "fake", "--embedding-dimensions", "4", "--min-similarity", "0"])

    report = json.loads(capsys.readouterr().out)
    assert report["benchmark_type"] == "local_fixture"
    assert report["provider_type"] == "fake"
    assert report["model"] == "fake-deterministic"
