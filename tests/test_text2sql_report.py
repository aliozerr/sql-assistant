from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from sql_assistant.evaluation.dataset import Difficulty
from sql_assistant.evaluation.query_profile import QueryProfile
from sql_assistant.evaluation.text2sql_report import (
    render_csv_report,
    render_markdown_report,
    render_model_comparison,
)
from sql_assistant.evaluation.text2sql_runner import (
    CaseAttempt,
    CaseOutcome,
    CaseResult,
    EvaluationResults,
)


def _profile(ms: float, cost: float) -> QueryProfile:
    return QueryProfile(
        dialect="postgresql",
        execution_ms=ms,
        total_cost=cost,
        shared_blocks_hit=100,
        shared_blocks_read=0,
        peak_memory_kb=64,
    )


def _attempt(outcome: CaseOutcome, *, sql: str) -> CaseAttempt:
    return CaseAttempt(
        outcome=outcome,
        latency_ms=900,
        execution_ms=5,
        total_tokens=120,
        memory_matched=False,
        memory_top_score=None,
        repaired=False,
        validation_passed=True,
        detail="results matched" if outcome is CaseOutcome.PASS else "row mismatch",
        generated_sql=sql,
        gold_execution_ms=4,
        gold_row_count=2,
        model_row_count=2 if outcome is CaseOutcome.PASS else 1,
        gold_result_preview=({"name": "Ada", "n": 3},),
        model_result_preview=({"name": "Ada", "n": 3 if outcome is CaseOutcome.PASS else 9},),
        gold_profile=_profile(4.0, 100.0),
        model_profile=_profile(8.0, 200.0),
    )


def _case(case_id: str, outcome: CaseOutcome, difficulty: Difficulty) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        difficulty=difficulty,
        tags=("join",),
        question=f"question for {case_id}",
        canonical_sql="SELECT name, count(*) AS n FROM t GROUP BY name",
        attempts=(_attempt(outcome, sql="SELECT name, count(*) FROM t GROUP BY name"),),
    )


def _results(model: str, *, fail: bool) -> EvaluationResults:
    cases = (
        _case("easy_1", CaseOutcome.PASS, Difficulty.EASY),
        _case("hard_1", CaseOutcome.WRONG_RESULT if fail else CaseOutcome.PASS, Difficulty.HARD),
    )
    return EvaluationResults(
        dataset_schema="pagila",
        dialect="postgres",
        provider_type="openai",
        model=model,
        repeats=1,
        cases=cases,
        dataset_hash="dataset-hash",
        dataset_schema_hash="dataset-schema-hash",
        database_schema_hash="database-schema-hash",
        prompt_hash="prompt-hash",
        source_revision="revision",
        database_connection_id="database-connection",
        memory_corpus_hash="disabled",
        generation_config={"llm_request_seed": 7},
    )


def test_markdown_report_proves_failures_and_efficiency() -> None:
    report = render_markdown_report(_results("deepseek", fail=True))

    assert "Execution accuracy:** 50.0%" in report
    assert "Attempt accuracy:** 50.0% (95% CI" in report
    assert "Provenance:** dataset `dataset-hash`" in report
    assert "## Failures (1)" in report
    assert "`hard_1`" in report
    # Both the gold and the model SQL appear as proof.
    assert "**Gold SQL**" in report and "**Model SQL**" in report
    # Efficiency line compares model vs gold (8ms model is slower than 4ms gold).
    assert "8.0ms" in report and "4.0ms" in report
    assert "median model/gold execution-time ratio 2.00×" in report


def test_csv_report_has_one_row_per_case() -> None:
    csv_text = render_csv_report(_results("deepseek", fail=True))

    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("model,dataset,case_id")
    assert len(lines) == 3  # header + 2 cases
    assert any("hard_1" in line and "False" in line for line in lines[1:])
    assert any("easy_1" in line and "True" in line for line in lines[1:])


def test_model_comparison_ranks_by_accuracy() -> None:
    table = render_model_comparison(
        [_results("deepseek", fail=True), _results("xiaomi", fail=False)]
    )

    assert "# Model comparison — pagila" in table
    # xiaomi (100%) should rank above deepseek (50%).
    assert table.index("xiaomi") < table.index("deepseek")
    assert "100.0%" in table and "50.0%" in table
    assert "Paired case deltas vs deepseek" in table
    assert "+1 improved" in table


def test_model_comparison_rejects_incompatible_run_manifests() -> None:
    baseline = _results("deepseek", fail=True)
    changed_prompt = replace(_results("xiaomi", fail=False), prompt_hash="other-prompt")

    with pytest.raises(ValueError, match="incompatible"):
        render_model_comparison([baseline, changed_prompt])


def test_model_comparison_rejects_different_database_connections() -> None:
    baseline = _results("deepseek", fail=True)
    other_database = replace(
        _results("xiaomi", fail=False),
        database_connection_id="other-database",
    )

    with pytest.raises(ValueError, match="incompatible"):
        render_model_comparison([baseline, other_database])


def test_write_reports_emits_per_model_files_and_comparison(tmp_path: Path) -> None:
    from sql_assistant.evaluation.text2sql_report_cli import write_reports

    written = write_reports(
        [_results("deepseek", fail=True), _results("xiaomi", fail=False)],
        report_dir=tmp_path,
    )

    names = {path.name for path in written}
    assert {
        "deepseek_pagila.md",
        "deepseek_pagila.csv",
        "deepseek_pagila.manifest.json",
    } <= names
    assert {
        "xiaomi_pagila.md",
        "xiaomi_pagila.csv",
        "xiaomi_pagila.manifest.json",
    } <= names
    assert "comparison_pagila.md" in names
    assert (tmp_path / "deepseek_pagila.md").read_text(encoding="utf-8").startswith(
        "# Text-to-SQL Benchmark"
    )
    manifest = json.loads(
        (tmp_path / "deepseek_pagila.manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["dataset_hash"] == "dataset-hash"
    assert manifest["generation_config"] == {"llm_request_seed": 7}


def test_write_reports_single_model_skips_comparison(tmp_path: Path) -> None:
    from sql_assistant.evaluation.text2sql_report_cli import write_reports

    written = write_reports([_results("solo", fail=False)], report_dir=tmp_path)

    assert not any(path.name.startswith("comparison_") for path in written)
