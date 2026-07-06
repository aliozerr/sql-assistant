from __future__ import annotations

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.query.query_safety_service import (
    evaluate_generated_sql_safety,
    serialize_query_safety_metadata,
)


def test_evaluate_generated_sql_safety_passes_known_references() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT o.country, SUM(o.revenue) FROM orders o GROUP BY o.country",
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.checks == {
        "validation_passed": True,
        "schema_references_known": True,
        "dialect_available": True,
    }
    assert result.warnings == []


def test_evaluate_generated_sql_safety_warns_for_unknown_references() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT o.missing_column FROM missing_orders o",
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "warning"
    assert result.checks["schema_references_known"] is False
    assert result.warnings == ["Unknown table referenced: missing_orders"]


def test_evaluate_generated_sql_safety_allows_select_output_alias_references() -> None:
    result = evaluate_generated_sql_safety(
        sql=(
            "SELECT o.country, SUM(o.revenue) AS PerformanceScore "
            "FROM orders o "
            "GROUP BY o.country "
            "ORDER BY PerformanceScore DESC"
        ),
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []


def test_evaluate_generated_sql_safety_warns_for_where_output_alias_reference() -> None:
    result = evaluate_generated_sql_safety(
        sql=(
            "SELECT o.country, SUM(o.revenue) AS PerformanceScore "
            "FROM orders o "
            "WHERE PerformanceScore > 100 "
            "GROUP BY o.country"
        ),
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "warning"
    assert result.warnings == [
        "Unknown unqualified column referenced: PerformanceScore"
    ]


def test_evaluate_generated_sql_safety_allows_aliased_cte_qualified_columns() -> None:
    result = evaluate_generated_sql_safety(
        sql=(
            "WITH country_revenue AS ("
            "SELECT o.country, SUM(o.revenue) AS total_revenue "
            "FROM orders o GROUP BY o.country"
            ") "
            "SELECT cr.country, cr.total_revenue FROM country_revenue cr "
            "ORDER BY cr.total_revenue DESC"
        ),
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []


def test_evaluate_generated_sql_safety_allows_derived_table_window_alias() -> None:
    result = evaluate_generated_sql_safety(
        sql=(
            "SELECT country, revenue FROM ("
            "SELECT o.country, o.revenue, "
            "ROW_NUMBER() OVER (PARTITION BY o.country ORDER BY o.revenue DESC) AS rn "
            "FROM orders o"
            ") ranked WHERE rn = 1 ORDER BY country"
        ),
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []


def test_evaluate_generated_sql_safety_allows_cte_output_references() -> None:
    result = evaluate_generated_sql_safety(
        sql=(
            "WITH country_revenue AS ("
            "SELECT o.country, SUM(o.revenue) AS total_revenue "
            "FROM orders o GROUP BY o.country"
            ") "
            "SELECT country, total_revenue FROM country_revenue "
            "ORDER BY total_revenue DESC"
        ),
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []


def test_evaluate_generated_sql_safety_skips_when_validation_failed() -> None:
    result = evaluate_generated_sql_safety(
        sql="DELETE FROM orders",
        dialect="sqlite",
        schema=_schema(),
        validation_passed=False,
    )

    assert result.status == "skipped"
    assert result.checks["validation_passed"] is False
    assert result.warnings == ["SQL validation did not pass."]


def test_serialize_query_safety_metadata_returns_secretless_payload() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT country FROM orders",
        dialect="sqlite",
        schema=_schema(),
        validation_passed=True,
    )

    assert serialize_query_safety_metadata(result) == {
        "status": "passed",
        "checks": {
            "validation_passed": True,
            "schema_references_known": True,
            "dialect_available": True,
        },
        "warnings": [],
    }


def _schema() -> DatabaseSchemaMetadata:
    return DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="orders",
                columns=[
                    DatabaseColumnMetadata(
                        name="country",
                        data_type="TEXT",
                        is_nullable=False,
                    ),
                    DatabaseColumnMetadata(
                        name="revenue",
                        data_type="NUMERIC",
                        is_nullable=False,
                    ),
                ],
            )
        ]
    )
