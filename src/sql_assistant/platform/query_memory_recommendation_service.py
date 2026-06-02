from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class QueryMemoryReviewRecommendation:
    """Non-authoritative review recommendation for a candidate memory."""

    recommendation: str
    score: float
    reasons: list[str] = field(default_factory=list)


def compute_query_memory_review_recommendation(
    *,
    pipeline_metadata: dict[str, object],
    feedback_summary: dict[str, object] | None = None,
) -> QueryMemoryReviewRecommendation:
    """Compute a conservative recommendation without changing candidate status."""

    reasons: list[str] = []
    score = 0.0

    if pipeline_metadata.get("query_pipeline_status") == "answered":
        score += 0.2
        reasons.append("pipeline_answered")
    if pipeline_metadata.get("sql_execution_status") == "succeeded":
        score += 0.25
        reasons.append("execution_succeeded")

    sql_validation = _metadata_dict(pipeline_metadata.get("sql_validation"))
    if sql_validation.get("is_valid") is True:
        score += 0.2
        reasons.append("validation_passed")

    quality_judge = _metadata_dict(pipeline_metadata.get("quality_judge"))
    quality_status = _optional_string(quality_judge.get("status"))
    quality_score = _optional_float(quality_judge.get("score"))
    if quality_status == "passed":
        score += 0.2
        reasons.append("quality_passed")
    elif quality_status in {"warning", "failed", "error"}:
        reasons.append(f"quality_{quality_status}")
    if quality_score is not None:
        score += min(max(quality_score, 0.0), 1.0) * 0.15

    feedback = feedback_summary or {}
    negative_feedback = _optional_int(feedback.get("negative")) or 0
    positive_feedback = _optional_int(feedback.get("positive")) or 0
    if negative_feedback > 0:
        reasons.append("negative_feedback_present")
        return QueryMemoryReviewRecommendation(
            recommendation="needs_review",
            score=round(min(score, 0.49), 2),
            reasons=reasons,
        )
    if positive_feedback > 0:
        score += 0.1
        reasons.append("positive_feedback_present")

    rounded_score = round(min(score, 1.0), 2)
    if rounded_score >= 0.85 and positive_feedback > 0:
        recommendation = "approve_candidate"
    elif rounded_score >= 0.85:
        recommendation = "needs_review"
        reasons.append("positive_feedback_missing")
    elif rounded_score < 0.45:
        recommendation = "reject_candidate"
    else:
        recommendation = "needs_review"
    return QueryMemoryReviewRecommendation(
        recommendation=recommendation,
        score=rounded_score,
        reasons=reasons,
    )


def serialize_query_memory_review_recommendation(
    recommendation: QueryMemoryReviewRecommendation,
) -> dict[str, object]:
    """Serialize candidate recommendation metadata for storage or responses."""

    return {
        "recommendation": recommendation.recommendation,
        "score": recommendation.score,
        "reasons": recommendation.reasons,
    }


def _metadata_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_float(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def _optional_int(value: object) -> int | None:
    return value if isinstance(value, int) else None
