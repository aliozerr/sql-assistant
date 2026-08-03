"""CLI: run the text-to-SQL benchmark for one or more models and write reports.

For each LLM connection it runs the dataset, then writes a Markdown proof report
and a per-case CSV; when more than one model is given it also writes a comparison
table. Unlike ``sql-assistant-benchmark`` this targets the human-facing report
artifacts (files on disk) rather than a stored evaluation run.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TextIO
from uuid import UUID

from sql_assistant.core.config import get_settings
from sql_assistant.db.session import get_session_factory
from sql_assistant.evaluation.dataset import load_text2sql_dataset
from sql_assistant.evaluation.text2sql_report import (
    build_evaluation_manifest,
    render_csv_report,
    render_markdown_report,
    render_model_comparison,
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
from sql_assistant.platform.workspace.service import get_workspace_by_id

_SLUG_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def _slug(value: str) -> str:
    slug = _SLUG_UNSAFE.sub("-", value).strip("-._")
    return slug or "model"


def write_reports(runs: Sequence[EvaluationResults], *, report_dir: Path) -> list[Path]:
    """Write per-model Markdown + CSV reports (and a comparison) to ``report_dir``.

    Returns the paths written. A multi-model comparison table is written only
    when at least two runs are supplied.
    """

    report_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for run in runs:
        stem = f"{_slug(run.model or 'model')}_{_slug(run.dataset_schema)}"
        markdown_path = report_dir / f"{stem}.md"
        csv_path = report_dir / f"{stem}.csv"
        manifest_path = report_dir / f"{stem}.manifest.json"
        markdown_path.write_text(render_markdown_report(run), encoding="utf-8")
        csv_path.write_text(render_csv_report(run), encoding="utf-8")
        manifest_path.write_text(
            json.dumps(build_evaluation_manifest(run), indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        written += [markdown_path, csv_path, manifest_path]
    if len(runs) > 1:
        comparison_path = report_dir / f"comparison_{_slug(runs[0].dataset_schema)}.md"
        comparison_path.write_text(render_model_comparison(runs), encoding="utf-8")
        written.append(comparison_path)
    return written


def _print_progress(model: str) -> Callable[[int, int, CaseResult], None]:
    def _progress(index: int, total: int, result: CaseResult) -> None:
        status = "pass" if result.passed else result.attempts[-1].outcome.value
        print(
            f"[{model}] [{index}/{total}] {result.case_id}: {status}",
            file=sys.stderr,
            flush=True,
        )

    return _progress


def main(argv: Sequence[str] | None = None) -> None:
    """Run the benchmark for each --llm-connection-id and write report files."""

    parser = argparse.ArgumentParser(description="Generate text-to-SQL benchmark reports.")
    parser.add_argument("--workspace-id", type=UUID, required=True)
    parser.add_argument("--database-connection-id", type=UUID, required=True)
    parser.add_argument(
        "--llm-connection-id",
        type=UUID,
        action="append",
        required=True,
        help="LLM connection to evaluate; repeat to compare several models.",
    )
    parser.add_argument("--dataset", default="northwind")
    parser.add_argument("--repeats", type=int, default=DEFAULT_REPEATS)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--report-dir", type=Path, default=Path("benchmark_reports"))
    parser.add_argument(
        "--memory-mode",
        choices=[mode.value for mode in EvaluationMemoryMode],
        default=EvaluationMemoryMode.ISOLATED.value,
        help="Use an isolated prompt by default; opt into workspace query memory explicitly.",
    )
    args = parser.parse_args(argv)
    dataset_file = (
        args.dataset if args.dataset.endswith(".json") else f"{args.dataset}_text2sql.json"
    )
    dataset = load_text2sql_dataset(dataset_file)

    settings = get_settings()
    args.report_dir.mkdir(parents=True, exist_ok=True)
    runs: list[EvaluationResults] = []
    with get_session_factory()() as session:
        workspace = get_workspace_by_id(session, args.workspace_id)
        if workspace is None:
            raise SystemExit("Workspace was not found.")
        database_connection = get_database_connection(
            session, workspace, args.database_connection_id
        )
        if database_connection is None:
            raise SystemExit("Database connection was not found.")
        for llm_connection_id in args.llm_connection_id:
            llm_connection = get_llm_provider_connection(session, workspace, llm_connection_id)
            if llm_connection is None:
                raise SystemExit(f"LLM connection {llm_connection_id} was not found.")
            model = llm_connection.default_model or str(llm_connection_id)
            # Stream the full per-case trace (gold + model SQL and their *full*
            # result rows) to a JSONL file for later manual auditing.
            trace_path = args.report_dir / f"{_slug(model)}_{_slug(dataset.schema)}.trace.jsonl"
            with trace_path.open("w", encoding="utf-8") as trace_file:

                def _write_trace(record: dict[str, object], sink: TextIO = trace_file) -> None:
                    sink.write(json.dumps(record, default=str) + "\n")

                runs.append(
                    run_text2sql_evaluation(
                        session,
                        dataset=dataset,
                        llm_connection=llm_connection,
                        database_connection=database_connection,
                        settings=settings,
                        repeats=args.repeats,
                        limit=args.limit,
                        on_progress=_print_progress(model),
                        on_trace=_write_trace,
                        memory_mode=EvaluationMemoryMode(args.memory_mode),
                    )
                )
            # Drop the run's uncommitted usage events before the next model.
            session.rollback()

    written = write_reports(runs, report_dir=args.report_dir)
    for path in written:
        print(path)


if __name__ == "__main__":
    main()
