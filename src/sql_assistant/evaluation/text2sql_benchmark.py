"""Aggregate, store and run the text-to-SQL accuracy benchmark.

``build_text2sql_report`` turns raw run results into a secretless, serialisable
report (overall, per-difficulty and per-tag execution accuracy plus latency,
token, memory and repair metrics). ``run_text2sql_benchmark`` wires the runner
to a workspace's connections, and ``main`` exposes it as a CLI.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from statistics import median
from uuid import UUID

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_session_factory
from sql_assistant.evaluation.dataset import (
    DEFAULT_DATASET_FILE,
    Difficulty,
    load_text2sql_dataset,
)
from sql_assistant.evaluation.text2sql_runner import (
    DEFAULT_REPEATS,
    CaseResult,
    EvaluationMemoryMode,
    EvaluationResults,
    run_text2sql_evaluation,
)
from sql_assistant.platform.metadata.database_connection_service import get_database_connection
from sql_assistant.platform.metadata.llm_provider_service import get_llm_provider_connection
from sql_assistant.platform.models import MaintenanceRunStatus
from sql_assistant.platform.observability.evaluation_run_service import create_evaluation_run
from sql_assistant.platform.observability.maintenance_run_service import (
    complete_maintenance_run,
    create_committed_maintenance_run,
    fail_committed_maintenance_run_after_rollback,
)
from sql_assistant.platform.workspace.service import get_workspace_by_id

BENCHMARK_TYPE = "text2sql_accuracy"
TASK_NAME = "text2sql_benchmark"
PASS_THRESHOLD = 0.6


def _percentile(values: Sequence[int], fraction: float) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(fraction * (len(ordered) - 1))))
    return ordered[index]


def _mean(values: Sequence[float]) -> float | None:
    return round(sum(values) / len(values), 4) if values else None


def _rate(items: Iterable[bool]) -> float:
    materialised = list(items)
    if not materialised:
        return 0.0
    return round(sum(1 for value in materialised if value) / len(materialised), 4)


def _wilson_interval(successes: int, total: int) -> list[float]:
    """Return a rounded 95% Wilson interval for attempt-level accuracy."""

    if total <= 0:
        return [0.0, 0.0]
    z = 1.96
    proportion = successes / total
    denominator = 1 + (z * z / total)
    center = (proportion + (z * z / (2 * total))) / denominator
    margin = (
        z
        * math.sqrt(
            (proportion * (1 - proportion) / total)
            + (z * z / (4 * total * total))
        )
        / denominator
    )
    return [round(max(0.0, center - margin), 4), round(min(1.0, center + margin), 4)]


def _tier_stats(cases: Sequence[CaseResult]) -> dict[str, object]:
    latencies = [attempt.latency_ms for case in cases for attempt in case.attempts]
    token_values = [
        case.avg_total_tokens for case in cases if case.avg_total_tokens is not None
    ]
    return {
        "count": len(cases),
        "execution_accuracy": _rate(case.passed for case in cases),
        "mean_pass_rate": _mean([case.pass_rate for case in cases]) or 0.0,
        "median_latency_ms": int(median(latencies)) if latencies else None,
        "avg_total_tokens": _mean(token_values),
    }


def build_text2sql_report(results: EvaluationResults) -> dict[str, object]:
    """Build a secretless, serialisable accuracy report from run results."""

    cases = results.cases
    all_attempts = [attempt for case in cases for attempt in case.attempts]
    latencies = [attempt.latency_ms for attempt in all_attempts]
    token_values = [case.avg_total_tokens for case in cases if case.avg_total_tokens is not None]

    outcome_counts: dict[str, int] = {}
    for attempt in all_attempts:
        outcome_counts[attempt.outcome.value] = outcome_counts.get(attempt.outcome.value, 0) + 1

    accuracy = _rate(case.passed for case in cases)
    attempt_accuracy = _rate(attempt.passed for attempt in all_attempts)
    unstable_case_rate = _rate(0 < case.pass_rate < 1 for case in cases)
    passed_attempts = sum(1 for attempt in all_attempts if attempt.passed)
    summary: dict[str, object] = {
        "total_cases": len(cases),
        "repeats": results.repeats,
        "execution_accuracy": accuracy,
        "attempt_accuracy": attempt_accuracy,
        "attempt_accuracy_ci95": _wilson_interval(passed_attempts, len(all_attempts)),
        "unstable_case_rate": unstable_case_rate,
        "mean_pass_rate": _mean([case.pass_rate for case in cases]) or 0.0,
        "median_latency_ms": int(median(latencies)) if latencies else None,
        "p95_latency_ms": _percentile(latencies, 0.95),
        "avg_total_tokens": _mean(token_values),
        "memory_match_rate": _rate(case.memory_matched for case in cases),
        "repair_rate": _rate(case.repaired for case in cases),
        "validation_rate": _rate(
            attempt.validation_passed is True
            for attempt in all_attempts
            if attempt.validation_passed is not None
        ),
        "outcome_counts": outcome_counts,
    }

    by_difficulty = {
        difficulty.value: _tier_stats([c for c in cases if c.difficulty is difficulty])
        for difficulty in Difficulty
    }
    all_tags = sorted({tag for case in cases for tag in case.tags})
    by_tag = {tag: _tier_stats([c for c in cases if tag in c.tags]) for tag in all_tags}

    case_reports = [
        {
            "case_id": case.case_id,
            "difficulty": case.difficulty.value,
            "tags": list(case.tags),
            "question": case.question,
            "passed": case.passed,
            "pass_rate": round(case.pass_rate, 4),
            "median_latency_ms": case.median_latency_ms,
            "avg_total_tokens": case.avg_total_tokens,
            "outcomes": [attempt.outcome.value for attempt in case.attempts],
            "last_detail": case.attempts[-1].detail if case.attempts else "",
        }
        for case in cases
    ]

    return {
        "benchmark_type": BENCHMARK_TYPE,
        "dataset_name": results.dataset_schema,
        "dialect": results.dialect,
        "provider_type": results.provider_type,
        "model": results.model,
        "memory_mode": results.memory_mode,
        "manifest": {
            "dataset_hash": results.dataset_hash,
            "dataset_schema_hash": results.dataset_schema_hash,
            "database_schema_hash": results.database_schema_hash,
            "memory_corpus_hash": results.memory_corpus_hash,
            "prompt_hash": results.prompt_hash,
            "source_revision": results.source_revision,
            "started_at": results.started_at,
            "generation_config": results.generation_config,
        },
        "status": "succeeded" if accuracy >= PASS_THRESHOLD else "warning",
        "summary": summary,
        "by_difficulty": by_difficulty,
        "by_tag": by_tag,
        "cases": case_reports,
    }


def run_text2sql_benchmark(
    session: Session,
    *,
    workspace_id: UUID,
    llm_connection_id: UUID,
    database_connection_id: UUID,
    settings: Settings,
    repeats: int = DEFAULT_REPEATS,
    limit: int | None = None,
    dataset_file: str = DEFAULT_DATASET_FILE,
    memory_mode: EvaluationMemoryMode = EvaluationMemoryMode.ISOLATED,
    on_progress: Callable[[int, int, CaseResult], None] | None = None,
) -> dict[str, object]:
    """Run the benchmark against a workspace's connections and return a report.

    The runner's uncommitted usage events are rolled back here so the evaluation
    does not pollute the workspace's real usage metrics.
    """

    workspace = get_workspace_by_id(session, workspace_id)
    if workspace is None:
        raise ValueError("Workspace was not found.")
    llm_connection = get_llm_provider_connection(session, workspace, llm_connection_id)
    if llm_connection is None:
        raise ValueError("LLM provider connection was not found.")
    database_connection = get_database_connection(session, workspace, database_connection_id)
    if database_connection is None:
        raise ValueError("Database connection was not found.")

    results = run_text2sql_evaluation(
        session,
        dataset=load_text2sql_dataset(dataset_file),
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        repeats=repeats,
        limit=limit,
        on_progress=on_progress,
        memory_mode=memory_mode,
    )
    report = build_text2sql_report(results)
    session.rollback()
    return report


def store_text2sql_report(
    session: Session,
    *,
    workspace_id: UUID,
    name: str,
    report: dict[str, object],
) -> UUID:
    """Store a benchmark report as a committed evaluation run; return its id."""

    workspace = get_workspace_by_id(session, workspace_id)
    if workspace is None:
        raise ValueError("Workspace was not found.")
    resolved_now = datetime.now(UTC)
    dataset_name = str(report["dataset_name"])
    status = str(report["status"])
    summary = report["summary"]
    if not isinstance(summary, dict):
        raise ValueError("Report summary was invalid.")

    maintenance_run = create_committed_maintenance_run(
        session,
        task_name=TASK_NAME,
        workspace=workspace,
        metadata={"benchmark_type": BENCHMARK_TYPE, "dataset_name": dataset_name, "name": name},
        now=resolved_now,
    )
    try:
        evaluation_run = create_evaluation_run(
            session,
            workspace=workspace,
            name=name,
            benchmark_type=BENCHMARK_TYPE,
            dataset_name=dataset_name,
            provider_type=_optional_string(report.get("provider_type")),
            model=_optional_string(report.get("model")),
            idempotency_key=f"{TASK_NAME}:{name}:{report.get('provider_type')}:{report.get('model')}",
            status=status,
            summary=summary,
            report=report,
        )
        session.flush()
        complete_maintenance_run(
            session,
            maintenance_run,
            status=(
                MaintenanceRunStatus.SUCCEEDED
                if status != "failed"
                else MaintenanceRunStatus.FAILED
            ),
            summary={"evaluation_run_id": str(evaluation_run.id), "status": status},
            now=resolved_now,
        )
        session.commit()
    except Exception as error:
        fail_committed_maintenance_run_after_rollback(
            session,
            maintenance_run.id,
            summary={"benchmark_type": BENCHMARK_TYPE, "name": name},
            error_code="text2sql_benchmark_store_failed",
            error_message=str(error),
            now=resolved_now,
        )
        raise
    return UUID(str(evaluation_run.id))


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def main(argv: Sequence[str] | None = None) -> None:
    """Run the text-to-SQL benchmark against a workspace's connections."""

    parser = argparse.ArgumentParser(description="Run the SQL Assistant text-to-SQL benchmark.")
    parser.add_argument("--workspace-id", type=UUID, required=True)
    parser.add_argument("--llm-connection-id", type=UUID, required=True)
    parser.add_argument("--database-connection-id", type=UUID, required=True)
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    parser.add_argument(
        "--limit", type=int, default=None, help="Only run the first N cases (quick check)."
    )
    parser.add_argument(
        "--dataset",
        default="northwind",
        help="Dataset to run: a bundled name (e.g. northwind, pagila) or a *.json filename.",
    )
    parser.add_argument("--name", default="Text-to-SQL benchmark")
    parser.add_argument(
        "--memory-mode",
        choices=[mode.value for mode in EvaluationMemoryMode],
        default=EvaluationMemoryMode.ISOLATED.value,
        help="Use an isolated prompt by default; opt into workspace query memory explicitly.",
    )
    parser.add_argument(
        "--store", action="store_true", help="Persist the report as an evaluation run."
    )
    args = parser.parse_args(argv)
    dataset_file = (
        args.dataset if args.dataset.endswith(".json") else f"{args.dataset}_text2sql.json"
    )

    def _print_progress(index: int, total: int, result: CaseResult) -> None:
        status = "pass" if result.passed else result.attempts[-1].outcome.value
        print(
            f"[{index}/{total}] {result.case_id}: {status} "
            f"(pass {result.pass_rate:.0%}, {result.median_latency_ms}ms)",
            file=sys.stderr,
            flush=True,
        )

    settings = get_settings()
    with get_session_factory()() as session:
        report = run_text2sql_benchmark(
            session,
            workspace_id=args.workspace_id,
            llm_connection_id=args.llm_connection_id,
            database_connection_id=args.database_connection_id,
            settings=settings,
            repeats=args.repeats,
            limit=args.limit,
            dataset_file=dataset_file,
            memory_mode=EvaluationMemoryMode(args.memory_mode),
            on_progress=_print_progress,
        )
        if args.store:
            evaluation_run_id = store_text2sql_report(
                session,
                workspace_id=args.workspace_id,
                name=args.name,
                report=report,
            )
            report["evaluation_run_id"] = str(evaluation_run_id)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
