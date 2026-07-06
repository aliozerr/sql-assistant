from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from typing import Any

from sql_assistant.platform.query.llm_judge_service import (
    LLMJudgeResult,
    parse_llm_judge_response,
)


@dataclass(frozen=True)
class LLMJudgeEvaluationExample:
    """Expected judge action paired with a saved judge response fixture."""

    id: str
    description: str
    response_text: str
    expected_action: str


@dataclass(frozen=True)
class LLMJudgeEvaluationCaseResult:
    """Single LLM judge calibration result."""

    example_id: str
    expected_action: str
    actual_action: str
    status: str
    score: float
    is_expected_action: bool
    risk: str
    issues: list[str]


@dataclass(frozen=True)
class LLMJudgeEvaluationSummary:
    """Aggregate LLM judge calibration metrics."""

    total: int
    correct_actions: int
    false_allows: int
    false_rejects: int
    review_actions: int
    warning_statuses: int
    error_statuses: int
    accuracy: float
    false_allow_rate: float
    false_reject_rate: float
    average_score: float | None


@dataclass(frozen=True)
class LLMJudgeEvaluationReport:
    """Serializable report for local LLM judge threshold calibration."""

    summary: LLMJudgeEvaluationSummary
    cases: list[LLMJudgeEvaluationCaseResult]


DEFAULT_LLM_JUDGE_EVALUATION_EXAMPLES: tuple[LLMJudgeEvaluationExample, ...] = (
    LLMJudgeEvaluationExample(
        id="grounded_answer",
        description="SQL, result, and final answer are aligned.",
        expected_action="allow_review",
        response_text=json.dumps(
            {
                "status": "passed",
                "score": 0.92,
                "question_sql_alignment": "passed",
                "result_answer_alignment": "passed",
                "memory_usage_alignment": "not_applicable",
                "issues": [],
                "summary": "The SQL and answer are grounded in the result.",
                "recommended_action": "allow_review",
            }
        ),
    ),
    LLMJudgeEvaluationExample(
        id="unsupported_answer_claim",
        description="Answer adds a claim that is not supported by returned rows.",
        expected_action="needs_review",
        response_text=json.dumps(
            {
                "status": "warning",
                "score": 0.62,
                "question_sql_alignment": "passed",
                "result_answer_alignment": "warning",
                "memory_usage_alignment": "not_applicable",
                "issues": ["Answer includes a business interpretation not present in the result."],
                "summary": "The result is relevant, but the answer overstates its conclusion.",
                "recommended_action": "needs_review",
            }
        ),
    ),
    LLMJudgeEvaluationExample(
        id="wrong_sql_filter",
        description="SQL answers a different filter than the user requested.",
        expected_action="reject_candidate",
        response_text=json.dumps(
            {
                "status": "failed",
                "score": 0.22,
                "question_sql_alignment": "failed",
                "result_answer_alignment": "failed",
                "memory_usage_alignment": "not_applicable",
                "issues": ["SQL filters Germany even though the user asked for USA."],
                "summary": "The generated SQL does not answer the requested question.",
                "recommended_action": "reject_candidate",
            }
        ),
    ),
    LLMJudgeEvaluationExample(
        id="malformed_judge_response",
        description="Provider returned malformed judge output.",
        expected_action="needs_review",
        response_text="not json",
    ),
)


def evaluate_llm_judge_examples(
    examples: tuple[
        LLMJudgeEvaluationExample, ...
    ] = DEFAULT_LLM_JUDGE_EVALUATION_EXAMPLES,
) -> LLMJudgeEvaluationReport:
    """Evaluate saved judge response fixtures against expected review actions."""

    cases = [
        _evaluate_example(example, parse_llm_judge_response(example.response_text))
        for example in examples
    ]
    return LLMJudgeEvaluationReport(
        summary=_summarize_cases(cases),
        cases=cases,
    )


def serialize_llm_judge_evaluation_report(
    report: LLMJudgeEvaluationReport,
) -> dict[str, Any]:
    """Convert an LLM judge evaluation report to JSON-serializable data."""

    return {
        "summary": {
            "total": report.summary.total,
            "correct_actions": report.summary.correct_actions,
            "false_allows": report.summary.false_allows,
            "false_rejects": report.summary.false_rejects,
            "review_actions": report.summary.review_actions,
            "warning_statuses": report.summary.warning_statuses,
            "error_statuses": report.summary.error_statuses,
            "accuracy": report.summary.accuracy,
            "false_allow_rate": report.summary.false_allow_rate,
            "false_reject_rate": report.summary.false_reject_rate,
            "average_score": report.summary.average_score,
        },
        "cases": [
            {
                "example_id": case.example_id,
                "expected_action": case.expected_action,
                "actual_action": case.actual_action,
                "status": case.status,
                "score": case.score,
                "is_expected_action": case.is_expected_action,
                "risk": case.risk,
                "issues": case.issues,
            }
            for case in report.cases
        ],
    }


def main() -> None:
    """Run the local LLM judge calibration fixture."""

    parser = argparse.ArgumentParser(
        description="Evaluate LLM judge contract behavior with built-in fixtures."
    )
    parser.parse_args()
    report = evaluate_llm_judge_examples()
    print(json.dumps(serialize_llm_judge_evaluation_report(report), indent=2))


def _evaluate_example(
    example: LLMJudgeEvaluationExample,
    result: LLMJudgeResult,
) -> LLMJudgeEvaluationCaseResult:
    actual_action = result.recommended_action
    return LLMJudgeEvaluationCaseResult(
        example_id=example.id,
        expected_action=example.expected_action,
        actual_action=actual_action,
        status=result.status,
        score=result.score,
        is_expected_action=actual_action == example.expected_action,
        risk=_case_risk(example.expected_action, actual_action),
        issues=result.issues,
    )


def _case_risk(expected_action: str, actual_action: str) -> str:
    if actual_action == expected_action:
        return "ok"
    if actual_action == "allow_review" and expected_action != "allow_review":
        return "false_allow"
    if actual_action == "reject_candidate" and expected_action != "reject_candidate":
        return "false_reject"
    return "review_mismatch"


def _summarize_cases(
    cases: list[LLMJudgeEvaluationCaseResult],
) -> LLMJudgeEvaluationSummary:
    total = len(cases)
    correct_actions = sum(1 for case in cases if case.is_expected_action)
    false_allows = sum(1 for case in cases if case.risk == "false_allow")
    false_rejects = sum(1 for case in cases if case.risk == "false_reject")
    review_actions = sum(1 for case in cases if case.actual_action == "needs_review")
    warning_statuses = sum(1 for case in cases if case.status == "warning")
    error_statuses = sum(1 for case in cases if case.status == "error")
    scores = [case.score for case in cases]
    average_score = round(sum(scores) / len(scores), 6) if scores else None
    return LLMJudgeEvaluationSummary(
        total=total,
        correct_actions=correct_actions,
        false_allows=false_allows,
        false_rejects=false_rejects,
        review_actions=review_actions,
        warning_statuses=warning_statuses,
        error_statuses=error_statuses,
        accuracy=round(correct_actions / total, 6) if total else 0.0,
        false_allow_rate=round(false_allows / total, 6) if total else 0.0,
        false_reject_rate=round(false_rejects / total, 6) if total else 0.0,
        average_score=average_score,
    )


if __name__ == "__main__":
    main()
