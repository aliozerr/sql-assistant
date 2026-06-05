from __future__ import annotations

import json

from sql_assistant.evaluation.llm_judge import (
    LLMJudgeEvaluationExample,
    evaluate_llm_judge_examples,
    serialize_llm_judge_evaluation_report,
)


def test_evaluate_llm_judge_examples_reports_action_metrics() -> None:
    examples = (
        LLMJudgeEvaluationExample(
            id="good",
            description="Good answer",
            expected_action="allow_review",
            response_text=json.dumps(
                {
                    "status": "passed",
                    "score": 0.9,
                    "question_sql_alignment": "passed",
                    "result_answer_alignment": "passed",
                    "memory_usage_alignment": "not_applicable",
                    "issues": [],
                    "summary": "Grounded.",
                    "recommended_action": "allow_review",
                }
            ),
        ),
        LLMJudgeEvaluationExample(
            id="bad",
            description="Bad answer",
            expected_action="reject_candidate",
            response_text=json.dumps(
                {
                    "status": "failed",
                    "score": 0.2,
                    "question_sql_alignment": "failed",
                    "result_answer_alignment": "failed",
                    "memory_usage_alignment": "not_applicable",
                    "issues": ["Wrong filter."],
                    "summary": "The SQL does not answer the question.",
                    "recommended_action": "reject_candidate",
                }
            ),
        ),
    )

    report = evaluate_llm_judge_examples(examples)

    assert report.summary.total == 2
    assert report.summary.correct_actions == 2
    assert report.summary.false_allows == 0
    assert report.summary.false_rejects == 0
    assert report.summary.accuracy == 1.0
    assert report.summary.average_score == 0.55
    assert report.cases[0].risk == "ok"
    assert report.cases[1].issues == ["Wrong filter."]


def test_evaluate_llm_judge_examples_flags_false_allow() -> None:
    report = evaluate_llm_judge_examples(
        (
            LLMJudgeEvaluationExample(
                id="too-generous",
                description="Judge allowed a weak candidate",
                expected_action="needs_review",
                response_text=json.dumps(
                    {
                        "status": "passed",
                        "score": 0.9,
                        "question_sql_alignment": "passed",
                        "result_answer_alignment": "passed",
                        "memory_usage_alignment": "not_applicable",
                        "issues": [],
                        "summary": "Looks grounded.",
                        "recommended_action": "allow_review",
                    }
                ),
            ),
        )
    )

    assert report.summary.false_allows == 1
    assert report.summary.false_allow_rate == 1.0
    assert report.cases[0].risk == "false_allow"


def test_evaluate_llm_judge_examples_treats_malformed_output_as_review() -> None:
    report = evaluate_llm_judge_examples(
        (
            LLMJudgeEvaluationExample(
                id="malformed",
                description="Malformed provider output",
                expected_action="needs_review",
                response_text="not json",
            ),
        )
    )

    assert report.summary.correct_actions == 1
    assert report.summary.error_statuses == 1
    assert report.summary.review_actions == 1
    assert report.cases[0].status == "error"


def test_serialize_llm_judge_evaluation_report_is_json_ready() -> None:
    report = evaluate_llm_judge_examples()

    serialized = serialize_llm_judge_evaluation_report(report)

    assert serialized["summary"]["total"] == len(report.cases)
    assert serialized["summary"]["accuracy"] == report.summary.accuracy
    assert serialized["cases"][0]["example_id"] == report.cases[0].example_id
    assert serialized["cases"][0]["actual_action"] == report.cases[0].actual_action
