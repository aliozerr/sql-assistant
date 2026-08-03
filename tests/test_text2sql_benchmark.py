from __future__ import annotations

from sql_assistant.evaluation.dataset import Difficulty
from sql_assistant.evaluation.text2sql_benchmark import build_text2sql_report
from sql_assistant.evaluation.text2sql_runner import (
    CaseAttempt,
    CaseOutcome,
    CaseResult,
    EvaluationResults,
)


def _attempt(
    outcome: CaseOutcome, *, latency_ms: int = 100, tokens: int | None = 50
) -> CaseAttempt:
    return CaseAttempt(
        outcome=outcome,
        latency_ms=latency_ms,
        execution_ms=10,
        total_tokens=tokens,
        memory_matched=outcome is CaseOutcome.PASS,
        memory_top_score=0.8 if outcome is CaseOutcome.PASS else None,
        repaired=False,
        validation_passed=True,
        detail=outcome.value,
    )


def _case(
    case_id: str,
    difficulty: Difficulty,
    outcomes: list[CaseOutcome],
    *,
    tags: tuple[str, ...] = (),
) -> CaseResult:
    return CaseResult(
        case_id=case_id,
        difficulty=difficulty,
        tags=tags,
        question=f"question {case_id}",
        canonical_sql="SELECT 1",
        attempts=tuple(_attempt(outcome) for outcome in outcomes),
    )


def _results(cases: tuple[CaseResult, ...], *, repeats: int = 2) -> EvaluationResults:
    return EvaluationResults(
        dataset_schema="northwind",
        dialect="sqlite",
        provider_type="openai",
        model="gpt-test",
        repeats=repeats,
        cases=cases,
    )


def test_report_top_level_and_summary() -> None:
    cases = (
        _case("e1", Difficulty.EASY, [CaseOutcome.PASS, CaseOutcome.PASS], tags=("aggregation",)),
        _case(
            "m1", Difficulty.MEDIUM, [CaseOutcome.PASS, CaseOutcome.WRONG_RESULT], tags=("join",)
        ),
        _case(
            "h1",
            Difficulty.HARD,
            [CaseOutcome.WRONG_RESULT, CaseOutcome.EXEC_ERROR],
            tags=("cte",),
        ),
    )
    report = build_text2sql_report(_results(cases))

    assert report["benchmark_type"] == "text2sql_accuracy"
    assert report["dataset_name"] == "northwind"
    assert report["model"] == "gpt-test"

    summary = report["summary"]
    assert isinstance(summary, dict)
    assert summary["total_cases"] == 3
    # A 1/2 tie is not a majority: only e1 passes, so 1/3 cases pass.
    assert summary["execution_accuracy"] == 0.3333
    assert summary["attempt_accuracy"] == 0.5
    assert summary["attempt_accuracy_ci95"] == [0.1876, 0.8124]
    assert summary["unstable_case_rate"] == 0.3333
    assert summary["outcome_counts"]["pass"] == 3
    assert summary["outcome_counts"]["wrong_result"] == 2
    assert summary["outcome_counts"]["exec_error"] == 1
    assert report["memory_mode"] == "isolated"
    assert isinstance(report["manifest"], dict)


def test_report_breaks_down_by_difficulty_and_tag() -> None:
    cases = (
        _case("e1", Difficulty.EASY, [CaseOutcome.PASS, CaseOutcome.PASS], tags=("aggregation",)),
        _case("e2", Difficulty.EASY, [CaseOutcome.WRONG_RESULT], tags=("filter",)),
        _case("h1", Difficulty.HARD, [CaseOutcome.PASS], tags=("cte", "join")),
    )
    report = build_text2sql_report(_results(cases))

    by_difficulty = report["by_difficulty"]
    assert isinstance(by_difficulty, dict)
    assert by_difficulty["easy"]["count"] == 2
    assert by_difficulty["easy"]["execution_accuracy"] == 0.5
    assert by_difficulty["hard"]["execution_accuracy"] == 1.0
    assert by_difficulty["medium"]["count"] == 0

    by_tag = report["by_tag"]
    assert isinstance(by_tag, dict)
    assert by_tag["cte"]["count"] == 1
    assert by_tag["cte"]["execution_accuracy"] == 1.0
    assert by_tag["filter"]["execution_accuracy"] == 0.0


def test_report_case_rows() -> None:
    cases = (_case("e1", Difficulty.EASY, [CaseOutcome.PASS, CaseOutcome.WRONG_RESULT]),)
    report = build_text2sql_report(_results(cases))
    case_rows = report["cases"]
    assert isinstance(case_rows, list)
    row = case_rows[0]
    assert row["case_id"] == "e1"
    assert row["pass_rate"] == 0.5
    assert row["outcomes"] == ["pass", "wrong_result"]


def test_report_status_warns_below_threshold() -> None:
    failing = tuple(
        _case(f"c{i}", Difficulty.EASY, [CaseOutcome.WRONG_RESULT]) for i in range(4)
    )
    assert build_text2sql_report(_results(failing))["status"] == "warning"
    passing = tuple(_case(f"p{i}", Difficulty.EASY, [CaseOutcome.PASS]) for i in range(4))
    assert build_text2sql_report(_results(passing))["status"] == "succeeded"
