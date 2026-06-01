from __future__ import annotations

import pytest

from sql_assistant.core.config import Settings
from sql_assistant.evaluation import query_memory
from sql_assistant.evaluation.query_memory import (
    QueryMemoryEvaluationExample,
    evaluate_query_memory_examples,
    serialize_query_memory_evaluation_report,
)
from sql_assistant.platform.embedding_service import EmbeddingResult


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
    assert report.summary.hit_rate == 1.0
    assert report.cases[0].matches[0].example_id == "customers"
    assert report.cases[0].matches[0].score == 1.0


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
        "hit_rate": 1.0,
        "no_match_rate": 0.0,
        "average_top_score": report.summary.average_top_score,
    }
    assert serialized["cases"][0]["question_id"] == "sales"
