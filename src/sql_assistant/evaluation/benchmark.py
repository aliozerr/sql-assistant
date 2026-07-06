from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_session_factory
from sql_assistant.evaluation.llm_judge import (
    evaluate_llm_judge_examples,
    serialize_llm_judge_evaluation_report,
)
from sql_assistant.evaluation.query_memory import (
    evaluate_query_memory_examples,
    evaluate_query_memory_recommendation_examples,
    serialize_query_memory_evaluation_report,
    serialize_query_memory_recommendation_evaluation_report,
)
from sql_assistant.platform.models import MaintenanceRunStatus
from sql_assistant.platform.observability.evaluation_run_service import create_evaluation_run
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_committed_maintenance_run,
    fail_committed_maintenance_run_after_rollback,
)
from sql_assistant.platform.workspace.service import get_workspace_by_id

TASK_NAME = "local_benchmark"


@dataclass(frozen=True)
class StoredLocalBenchmarkReport:
    """Identifiers produced when a local benchmark report is stored."""

    evaluation_run_id: UUID
    maintenance_run_id: UUID


def run_local_benchmark(
    settings: Settings,
    *,
    top_k: int | None = None,
    min_similarity: float | None = None,
    strong_similarity: float | None = None,
) -> dict[str, object]:
    """Run local benchmark fixtures and return a secretless combined report."""

    retrieval_report = evaluate_query_memory_examples(
        settings,
        top_k=top_k,
        min_similarity=min_similarity,
        strong_similarity=strong_similarity,
    )
    recommendation_report = evaluate_query_memory_recommendation_examples()
    judge_report = evaluate_llm_judge_examples()
    serialized_retrieval_report = serialize_query_memory_evaluation_report(retrieval_report)
    serialized_recommendation_report = serialize_query_memory_recommendation_evaluation_report(
        recommendation_report
    )
    serialized_judge_report = serialize_llm_judge_evaluation_report(judge_report)
    return {
        "benchmark_type": "local_fixture",
        "dataset_name": "built_in_northwind",
        "provider_type": retrieval_report.provider_type,
        "model": retrieval_report.model,
        "status": _benchmark_status(
            serialized_retrieval_report,
            serialized_recommendation_report,
            serialized_judge_report,
        ),
        "summary": {
            "retrieval": serialized_retrieval_report["summary"],
            "recommendation": serialized_recommendation_report["summary"],
            "llm_judge": serialized_judge_report["summary"],
        },
        "reports": {
            "retrieval": serialized_retrieval_report,
            "recommendation": serialized_recommendation_report,
            "llm_judge": serialized_judge_report,
        },
    }


def store_local_benchmark_report(
    session: Session,
    *,
    workspace_id: UUID,
    name: str,
    report: dict[str, object],
) -> StoredLocalBenchmarkReport:
    """Store a local benchmark report for a workspace and commit it."""

    workspace = get_workspace_by_id(session, workspace_id)
    if workspace is None:
        raise ValueError("Workspace was not found.")
    resolved_now = datetime.now(UTC)
    maintenance_run = create_committed_maintenance_run(
        session,
        task_name=TASK_NAME,
        workspace=workspace,
        metadata={
            "benchmark_type": str(report["benchmark_type"]),
            "dataset_name": str(report["dataset_name"]),
            "name": name,
        },
        now=resolved_now,
    )
    try:
        evaluation_run = create_evaluation_run(
            session,
            workspace=workspace,
            name=name,
            benchmark_type=str(report["benchmark_type"]),
            dataset_name=str(report["dataset_name"]),
            provider_type=_optional_string(report.get("provider_type")),
            model=_optional_string(report.get("model")),
            idempotency_key=_local_benchmark_idempotency_key(name, report),
            status=str(report["status"]),
            summary=_dict_value(report["summary"]),
            report=_dict_value(report),
        )
        session.flush()
        complete_maintenance_run(
            session,
            maintenance_run,
            status=_maintenance_status(str(report["status"])),
            summary={
                "benchmark_type": str(report["benchmark_type"]),
                "dataset_name": str(report["dataset_name"]),
                "evaluation_run_id": str(evaluation_run.id),
                "status": str(report["status"]),
            },
            now=resolved_now,
        )
        session.commit()
    except Exception as error:
        fail_committed_maintenance_run_after_rollback(
            session,
            maintenance_run.id,
            summary={
                "benchmark_type": str(report.get("benchmark_type")),
                "dataset_name": str(report.get("dataset_name")),
                "name": name,
            },
            error_code="local_benchmark_store_failed",
            error_message=str(error),
            now=resolved_now,
        )
        raise
    return StoredLocalBenchmarkReport(
        evaluation_run_id=evaluation_run.id,
        maintenance_run_id=maintenance_run.id,
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Run local benchmark fixtures and optionally store the report."""

    parser = argparse.ArgumentParser(description="Run SQL Assistant local benchmark fixtures.")
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--min-similarity", type=float, default=None)
    parser.add_argument("--strong-similarity", type=float, default=None)
    parser.add_argument(
        "--embedding-provider",
        choices=["fake", "configured"],
        default="fake",
        help="Use deterministic fake embeddings by default, or configured provider settings.",
    )
    parser.add_argument("--embedding-dimensions", type=int, default=8)
    parser.add_argument("--workspace-id", type=UUID, default=None)
    parser.add_argument("--name", default="Local benchmark")
    args = parser.parse_args(argv)

    settings = _benchmark_settings(
        get_settings(),
        embedding_provider=args.embedding_provider,
        embedding_dimensions=args.embedding_dimensions,
    )
    report = run_local_benchmark(
        settings,
        top_k=args.top_k,
        min_similarity=args.min_similarity,
        strong_similarity=args.strong_similarity,
    )
    if args.workspace_id is not None:
        with get_session_factory()() as session:
            stored_report = store_local_benchmark_report(
                session,
                workspace_id=args.workspace_id,
                name=args.name,
                report=report,
            )
        report["evaluation_run_id"] = str(stored_report.evaluation_run_id)
        report["maintenance_run_id"] = str(stored_report.maintenance_run_id)
    print(json.dumps(report, indent=2))


def _benchmark_settings(
    settings: Settings,
    *,
    embedding_provider: str,
    embedding_dimensions: int,
) -> Settings:
    if embedding_provider == "configured":
        return settings
    return settings.model_copy(
        update={
            "embedding_provider_type": "fake",
            "embedding_dimensions": embedding_dimensions,
        }
    )


def _local_benchmark_idempotency_key(name: str, report: dict[str, object]) -> str:
    """Return a stable key for retrying the same local benchmark storage."""

    parts = [
        "local_benchmark",
        name,
        str(report.get("benchmark_type")),
        str(report.get("dataset_name")),
        str(report.get("provider_type")),
        str(report.get("model")),
    ]
    return ":".join(parts)


def _benchmark_status(*reports: dict[str, Any]) -> str:
    for report in reports:
        summary = report.get("summary")
        if not isinstance(summary, dict):
            return "failed"
        if summary.get("failed", 0) or summary.get("misses", 0):
            return "warning"
        if summary.get("false_allows", 0) or summary.get("false_rejects", 0):
            return "warning"
    return "succeeded"


def _maintenance_status(status: str) -> MaintenanceRunStatus:
    if status == "failed":
        return MaintenanceRunStatus.FAILED
    return MaintenanceRunStatus.SUCCEEDED


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _dict_value(value: object) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ValueError("Benchmark report included invalid object data.")
    return value


if __name__ == "__main__":
    main()
