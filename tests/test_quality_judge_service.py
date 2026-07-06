from __future__ import annotations

from sql_assistant.platform.query.quality_judge_service import (
    evaluate_deterministic_quality,
    serialize_quality_judge_metadata,
)
from sql_assistant.platform.query.query_safety_service import QuerySafetyCheckResult


def test_evaluate_deterministic_quality_passes_successful_answer() -> None:
    result = evaluate_deterministic_quality(
        question="Show revenue by country",
        sql="SELECT country, revenue FROM orders",
        validation_passed=True,
        query_safety=QuerySafetyCheckResult(
            status="passed",
            checks={
                "validation_passed": True,
                "schema_references_known": True,
                "dialect_available": True,
            },
        ),
        execution_status="succeeded",
        execution_metadata={
            "columns": ["country", "revenue"],
            "rows": [{"country": "TR", "revenue": 120}],
            "row_count": 1,
        },
        answer_synthesis_status="succeeded",
    )

    assert serialize_quality_judge_metadata(result) == {
        "status": "passed",
        "mode": "deterministic",
        "question_sql_alignment": "passed",
        "result_answer_alignment": "passed",
        "memory_usage_alignment": "not_run",
        "score": 1.0,
        "warnings": [],
        "error_code": None,
    }


def test_evaluate_deterministic_quality_warns_for_empty_result() -> None:
    result = evaluate_deterministic_quality(
        question="Show revenue by country",
        sql="SELECT country, revenue FROM orders",
        validation_passed=True,
        query_safety=QuerySafetyCheckResult(
            status="passed",
            checks={
                "validation_passed": True,
                "schema_references_known": True,
                "dialect_available": True,
            },
        ),
        execution_status="succeeded",
        execution_metadata={"columns": ["country", "revenue"], "rows": [], "row_count": 0},
        answer_synthesis_status="succeeded",
    )

    assert result.status == "warning"
    assert result.result_answer_alignment == "warning"
    assert result.score == 0.8
    assert result.warnings == ["SQL execution returned no rows."]


def test_evaluate_deterministic_quality_fails_invalid_sql() -> None:
    result = evaluate_deterministic_quality(
        question="Delete orders",
        sql="DELETE FROM orders",
        validation_passed=False,
        query_safety=QuerySafetyCheckResult(
            status="skipped",
            checks={
                "validation_passed": False,
                "schema_references_known": False,
                "dialect_available": True,
            },
            warnings=["SQL validation did not pass."],
        ),
        execution_status="not_started",
    )

    assert result.status == "failed"
    assert result.question_sql_alignment == "failed"
    assert result.result_answer_alignment == "not_run"
    assert result.score == 0.0
    assert result.error_code == "quality_check_failed"
    assert result.warnings == [
        "Generated SQL failed read-only validation.",
        "SQL execution did not start.",
    ]
