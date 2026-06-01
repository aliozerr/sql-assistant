from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from typing import Any

from sql_assistant.core.config import Settings, get_settings
from sql_assistant.platform.embedding_service import create_embedding
from sql_assistant.platform.query_memory_retrieval_service import normalized_cosine_similarity


@dataclass(frozen=True)
class QueryMemoryEvaluationExample:
    """Question and approved SQL pair used to evaluate retrieval ranking."""

    id: str
    question: str
    sql: str
    explanation: str
    dialect: str = "sqlite"
    schema_hash: str = "northwind"
    expected_match_id: str | None = None


@dataclass(frozen=True)
class QueryMemoryEvaluationMatch:
    """Ranked in-memory match produced by the evaluation fixture."""

    example_id: str
    score: float
    is_expected: bool


@dataclass(frozen=True)
class QueryMemoryEvaluationCaseResult:
    """Single evaluation query result."""

    question_id: str
    expected_match_id: str
    status: str
    top_score: float | None
    matches: list[QueryMemoryEvaluationMatch]


@dataclass(frozen=True)
class QueryMemoryEvaluationSummary:
    """Aggregate retrieval metrics for an evaluation run."""

    total: int
    hits: int
    misses: int
    no_matches: int
    hit_rate: float
    no_match_rate: float
    average_top_score: float | None


@dataclass(frozen=True)
class QueryMemoryEvaluationReport:
    """Serializable evaluation report for local threshold calibration."""

    provider_type: str | None
    model: str | None
    dimensions: int | None
    top_k: int
    min_similarity: float
    strong_similarity: float
    summary: QueryMemoryEvaluationSummary
    cases: list[QueryMemoryEvaluationCaseResult]


DEFAULT_NORTHWIND_EVALUATION_EXAMPLES: tuple[QueryMemoryEvaluationExample, ...] = (
    QueryMemoryEvaluationExample(
        id="top-customers-by-orders",
        question="En cok siparis veren musterileri getir",
        sql=(
            "SELECT c.CustomerID, c.CompanyName, COUNT(o.OrderID) AS OrderCount "
            "FROM Customers c JOIN Orders o ON o.CustomerID = c.CustomerID "
            "GROUP BY c.CustomerID, c.CompanyName ORDER BY OrderCount DESC LIMIT 10"
        ),
        explanation="Finds customers with the highest order counts.",
    ),
    QueryMemoryEvaluationExample(
        id="sales-by-country",
        question="En cok satis yapilan ulkeleri getir",
        sql=(
            "SELECT c.Country, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) "
            "AS TotalSales FROM Customers c JOIN Orders o ON o.CustomerID = c.CustomerID "
            "JOIN `Order Details` od ON od.OrderID = o.OrderID "
            "GROUP BY c.Country ORDER BY TotalSales DESC"
        ),
        explanation="Aggregates order detail revenue by customer country.",
    ),
    QueryMemoryEvaluationExample(
        id="usa-top-customer-details",
        question="USA de en cok siparis veren musterinin tum bilgilerini getir",
        sql=(
            "SELECT c.* FROM Customers c JOIN Orders o ON o.CustomerID = c.CustomerID "
            "WHERE c.Country = 'USA' GROUP BY c.CustomerID "
            "ORDER BY COUNT(o.OrderID) DESC LIMIT 1"
        ),
        explanation="Returns the full customer row for the top ordering USA customer.",
    ),
    QueryMemoryEvaluationExample(
        id="product-revenue-ranking",
        question="Urunleri toplam satis tutarina gore sirala",
        sql=(
            "SELECT p.ProductName, SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) "
            "AS TotalSales FROM Products p JOIN `Order Details` od "
            "ON od.ProductID = p.ProductID GROUP BY p.ProductName "
            "ORDER BY TotalSales DESC"
        ),
        explanation="Ranks products by total revenue.",
    ),
    QueryMemoryEvaluationExample(
        id="monthly-sales",
        question="Aylara gore toplam satislari listele",
        sql=(
            "SELECT strftime('%Y-%m', o.OrderDate) AS SalesMonth, "
            "SUM(od.UnitPrice * od.Quantity * (1 - od.Discount)) AS TotalSales "
            "FROM Orders o JOIN `Order Details` od ON od.OrderID = o.OrderID "
            "GROUP BY SalesMonth ORDER BY SalesMonth"
        ),
        explanation="Aggregates revenue by order month.",
    ),
)


def evaluate_query_memory_examples(
    settings: Settings,
    examples: tuple[
        QueryMemoryEvaluationExample, ...
    ] = DEFAULT_NORTHWIND_EVALUATION_EXAMPLES,
    *,
    top_k: int | None = None,
    min_similarity: float | None = None,
    strong_similarity: float | None = None,
) -> QueryMemoryEvaluationReport:
    """Evaluate approved-memory retrieval quality with local example fixtures."""

    resolved_top_k = top_k if top_k is not None else settings.query_memory_top_k
    resolved_min_similarity = (
        min_similarity if min_similarity is not None else settings.query_memory_min_similarity
    )
    resolved_strong_similarity = (
        strong_similarity
        if strong_similarity is not None
        else settings.query_memory_strong_similarity
    )
    candidate_embeddings = {
        example.id: create_embedding(settings, _build_example_embedding_text(example)).embedding
        for example in examples
    }
    cases: list[QueryMemoryEvaluationCaseResult] = []
    for example in examples:
        expected_match_id = example.expected_match_id or example.id
        query_embedding = create_embedding(settings, example.question).embedding
        ranked_matches = sorted(
            (
                QueryMemoryEvaluationMatch(
                    example_id=candidate.id,
                    score=normalized_cosine_similarity(
                        query_embedding,
                        candidate_embeddings[candidate.id],
                    ),
                    is_expected=candidate.id == expected_match_id,
                )
                for candidate in examples
            ),
            key=lambda match: match.score,
            reverse=True,
        )
        matches = [
            match
            for match in ranked_matches
            if match.score >= resolved_min_similarity
        ][:resolved_top_k]
        status = _case_status(matches, expected_match_id)
        cases.append(
            QueryMemoryEvaluationCaseResult(
                question_id=example.id,
                expected_match_id=expected_match_id,
                status=status,
                top_score=matches[0].score if matches else None,
                matches=matches,
            )
        )

    summary = _summarize_cases(cases)
    return QueryMemoryEvaluationReport(
        provider_type=settings.embedding_provider_type,
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        top_k=resolved_top_k,
        min_similarity=resolved_min_similarity,
        strong_similarity=resolved_strong_similarity,
        summary=summary,
        cases=cases,
    )


def serialize_query_memory_evaluation_report(
    report: QueryMemoryEvaluationReport,
) -> dict[str, Any]:
    """Convert a retrieval evaluation report to JSON-serializable data."""

    return {
        "provider_type": report.provider_type,
        "model": report.model,
        "dimensions": report.dimensions,
        "top_k": report.top_k,
        "min_similarity": report.min_similarity,
        "strong_similarity": report.strong_similarity,
        "summary": {
            "total": report.summary.total,
            "hits": report.summary.hits,
            "misses": report.summary.misses,
            "no_matches": report.summary.no_matches,
            "hit_rate": report.summary.hit_rate,
            "no_match_rate": report.summary.no_match_rate,
            "average_top_score": report.summary.average_top_score,
        },
        "cases": [
            {
                "question_id": case.question_id,
                "expected_match_id": case.expected_match_id,
                "status": case.status,
                "top_score": case.top_score,
                "matches": [
                    {
                        "example_id": match.example_id,
                        "score": match.score,
                        "is_expected": match.is_expected,
                    }
                    for match in case.matches
                ],
            }
            for case in report.cases
        ],
    }


def main() -> None:
    """Run the local query-memory retrieval evaluation fixture."""

    parser = argparse.ArgumentParser(
        description="Evaluate query-memory retrieval with built-in Northwind examples."
    )
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--min-similarity", type=float, default=None)
    parser.add_argument("--strong-similarity", type=float, default=None)
    args = parser.parse_args()
    report = evaluate_query_memory_examples(
        get_settings(),
        top_k=args.top_k,
        min_similarity=args.min_similarity,
        strong_similarity=args.strong_similarity,
    )
    print(json.dumps(serialize_query_memory_evaluation_report(report), indent=2))


def _build_example_embedding_text(example: QueryMemoryEvaluationExample) -> str:
    return "\n".join(
        [
            f"Question: {example.question}",
            f"SQL: {example.sql}",
            f"Explanation: {example.explanation}",
            f"Dialect: {example.dialect}",
            f"Schema hash: {example.schema_hash}",
        ]
    )


def _case_status(
    matches: list[QueryMemoryEvaluationMatch],
    expected_match_id: str,
) -> str:
    if not matches:
        return "no_match"
    return "hit" if any(match.example_id == expected_match_id for match in matches) else "miss"


def _summarize_cases(
    cases: list[QueryMemoryEvaluationCaseResult],
) -> QueryMemoryEvaluationSummary:
    total = len(cases)
    hits = sum(1 for case in cases if case.status == "hit")
    no_matches = sum(1 for case in cases if case.status == "no_match")
    misses = total - hits - no_matches
    top_scores = [case.top_score for case in cases if case.top_score is not None]
    average_top_score = (
        round(sum(top_scores) / len(top_scores), 6) if top_scores else None
    )
    return QueryMemoryEvaluationSummary(
        total=total,
        hits=hits,
        misses=misses,
        no_matches=no_matches,
        hit_rate=round(hits / total, 6) if total else 0.0,
        no_match_rate=round(no_matches / total, 6) if total else 0.0,
        average_top_score=average_top_score,
    )


if __name__ == "__main__":
    main()
