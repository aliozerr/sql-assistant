from __future__ import annotations

from sql_assistant.platform.query_memory_recommendation_service import (
    compute_query_memory_review_recommendation,
    serialize_query_memory_review_recommendation,
)


def test_recommendation_approves_strong_safe_candidate() -> None:
    result = compute_query_memory_review_recommendation(
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "sql_execution_status": "succeeded",
            "sql_validation": {"is_valid": True},
            "quality_judge": {"status": "passed", "score": 0.9},
        },
        feedback_summary={"positive": 1, "negative": 0},
    )

    assert serialize_query_memory_review_recommendation(result) == {
        "recommendation": "approve_candidate",
        "score": 1.0,
        "reasons": [
            "pipeline_answered",
            "execution_succeeded",
            "validation_passed",
            "quality_passed",
            "positive_feedback_present",
        ],
    }


def test_recommendation_needs_review_when_negative_feedback_exists() -> None:
    result = compute_query_memory_review_recommendation(
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "sql_execution_status": "succeeded",
            "sql_validation": {"is_valid": True},
            "quality_judge": {"status": "passed", "score": 0.9},
        },
        feedback_summary={"positive": 2, "negative": 1},
    )

    assert result.recommendation == "needs_review"
    assert result.score == 0.49
    assert "negative_feedback_present" in result.reasons


def test_recommendation_rejects_weak_candidate() -> None:
    result = compute_query_memory_review_recommendation(
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "sql_execution_status": "failed",
            "sql_validation": {"is_valid": False},
            "quality_judge": {"status": "failed", "score": 0.2},
        },
    )

    assert result.recommendation == "reject_candidate"
    assert result.score == 0.23
    assert result.reasons == ["pipeline_answered", "quality_failed"]


def test_recommendation_waits_for_feedback_before_approve_candidate() -> None:
    result = compute_query_memory_review_recommendation(
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "sql_execution_status": "succeeded",
            "sql_validation": {"is_valid": True},
            "quality_judge": {"status": "passed", "score": 0.9},
        },
    )

    assert result.recommendation == "needs_review"
    assert result.score == 0.99
    assert "positive_feedback_missing" in result.reasons
