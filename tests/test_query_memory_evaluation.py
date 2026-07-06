from __future__ import annotations

import pytest

from sql_assistant.core.config import Settings
from sql_assistant.evaluation import query_memory
from sql_assistant.evaluation.query_memory import (
    QueryMemoryEvaluationExample,
    evaluate_query_memory_examples,
    evaluate_query_memory_recommendation_examples,
    serialize_query_memory_evaluation_report,
    serialize_query_memory_recommendation_evaluation_report,
)
from sql_assistant.platform.memory.embedding_service import EmbeddingResult


def test_evaluate_query_memory_examples_reports_hits_and_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    examples = (
        QueryMemoryEvaluationExample(
            id="customers",
            question="top customers",
            sql="SELECT * FROM customers",
            explanation="Customer query",
        ),
        QueryMemoryEvaluationExample(
            id="products",
            question="top products",
            sql="SELECT * FROM products",
            explanation="Product query",
        ),
    )

    def fake_create_embedding(_settings: Settings, text: str) -> EmbeddingResult:
        if "customers" in text:
            embedding = [1.0, 0.0]
        elif "products" in text:
            embedding = [0.0, 1.0]
        else:
            embedding = [-1.0, 0.0]
        return EmbeddingResult(
            embedding=embedding,
            provider_type="fake",
            model="fake",
            dimensions=2,
        )

    monkeypatch.setattr(query_memory, "create_embedding", fake_create_embedding)

    report = evaluate_query_memory_examples(
        Settings(
            embedding_provider_type="fake",
            embedding_dimensions=2,
            query_memory_top_k=1,
            query_memory_min_similarity=0.70,
        ),
        examples,
        min_similarity=0.0,
    )

    assert report.summary.total == 2
    assert report.min_similarity == 0.0
    assert report.summary.hits == 2
    assert report.summary.misses == 0
    assert report.summary.no_matches == 0
    assert report.summary.strong_hits == 2
    assert report.summary.hit_rate == 1.0
    assert report.summary.strong_hit_rate == 1.0
    assert report.cases[0].matches[0].example_id == "customers"
    assert report.cases[0].matches[0].score == 1.0
    assert report.cases[0].is_strong_match is True


def test_evaluate_query_memory_examples_uses_probe_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    examples = (
        QueryMemoryEvaluationExample(
            id="customers",
            question="top customers",
            probe_question="best buyers",
            sql="SELECT * FROM customers",
            explanation="Customer query",
        ),
        QueryMemoryEvaluationExample(
            id="products",
            question="top products",
            sql="SELECT * FROM products",
            explanation="Product query",
        ),
    )
    seen_texts: list[str] = []

    def fake_create_embedding(_settings: Settings, text: str) -> EmbeddingResult:
        seen_texts.append(text)
        if text == "best buyers" or "customers" in text:
            embedding = [1.0, 0.0]
        else:
            embedding = [0.0, 1.0]
        return EmbeddingResult(
            embedding=embedding,
            provider_type="fake",
            model="fake",
            dimensions=2,
        )

    monkeypatch.setattr(query_memory, "create_embedding", fake_create_embedding)

    report = evaluate_query_memory_examples(
        Settings(embedding_provider_type="fake", embedding_dimensions=2),
        examples,
        min_similarity=0.0,
    )

    assert "best buyers" in seen_texts
    assert report.cases[0].status == "hit"


def test_serialize_query_memory_evaluation_report_is_json_ready() -> None:
    report = evaluate_query_memory_examples(
        Settings(
            embedding_provider_type="fake",
            embedding_dimensions=4,
            query_memory_top_k=2,
            query_memory_min_similarity=0.0,
        ),
        (
            QueryMemoryEvaluationExample(
                id="sales",
                question="sales by country",
                sql="SELECT country FROM sales",
                explanation="Sales query",
            ),
        ),
    )

    serialized = serialize_query_memory_evaluation_report(report)

    assert serialized["provider_type"] == "fake"
    assert serialized["top_k"] == 2
    assert serialized["summary"] == {
        "total": 1,
        "hits": 1,
        "misses": 0,
        "no_matches": 0,
        "strong_hits": report.summary.strong_hits,
        "hit_rate": 1.0,
        "no_match_rate": 0.0,
        "strong_hit_rate": report.summary.strong_hit_rate,
        "average_top_score": report.summary.average_top_score,
    }
    assert serialized["cases"][0]["question_id"] == "sales"
    assert serialized["cases"][0]["is_strong_match"] == report.cases[0].is_strong_match


def test_evaluate_query_memory_recommendation_examples_reports_policy_metrics() -> None:
    report = evaluate_query_memory_recommendation_examples()

    assert report.summary.total == 4
    assert report.summary.passed == 4
    assert report.summary.failed == 0
    assert report.summary.false_allows == 0
    assert report.summary.false_rejects == 0
    assert report.summary.warning_count == 2
    assert report.summary.pass_rate == 1.0
    assert {case.actual_recommendation for case in report.cases} == {
        "approve_candidate",
        "needs_review",
        "reject_candidate",
    }


def test_serialize_query_memory_recommendation_report_is_json_ready() -> None:
    serialized = serialize_query_memory_recommendation_evaluation_report(
        evaluate_query_memory_recommendation_examples()
    )

    assert serialized["summary"]["total"] == 4
    assert serialized["summary"]["pass_rate"] == 1.0
    assert serialized["cases"][0]["expected_recommendation"] == "approve_candidate"
