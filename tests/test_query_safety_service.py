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


def _multi_schema() -> DatabaseSchemaMetadata:
    return DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="customer",
                schema_name="sales",
                columns=[
                    DatabaseColumnMetadata(name="id", data_type="INTEGER", is_nullable=False),
                    DatabaseColumnMetadata(name="region", data_type="TEXT", is_nullable=True),
                ],
            ),
            DatabaseTableMetadata(
                name="customer",
                schema_name="person",
                columns=[
                    DatabaseColumnMetadata(name="id", data_type="INTEGER", is_nullable=False),
                    DatabaseColumnMetadata(name="email", data_type="TEXT", is_nullable=True),
                ],
            ),
            DatabaseTableMetadata(
                name="orders",
                schema_name="sales",
                columns=[
                    DatabaseColumnMetadata(name="id", data_type="INTEGER", is_nullable=False),
                    DatabaseColumnMetadata(
                        name="customer_id", data_type="INTEGER", is_nullable=False
                    ),
                ],
            ),
            DatabaseTableMetadata(
                name="audit",
                columns=[
                    DatabaseColumnMetadata(name="note", data_type="TEXT", is_nullable=True),
                ],
            ),
        ]
    )


def test_qualified_references_resolve_per_schema() -> None:
    result = evaluate_generated_sql_safety(
        sql=(
            "SELECT c.email, o.id FROM person.customer c "
            "JOIN sales.orders o ON o.customer_id = c.id"
        ),
        dialect="postgres",
        schema=_multi_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []


def test_column_of_another_schemas_same_named_table_is_flagged() -> None:
    # `region` belongs to sales.customer, not person.customer.
    result = evaluate_generated_sql_safety(
        sql="SELECT c.region FROM person.customer c",
        dialect="postgres",
        schema=_multi_schema(),
        validation_passed=True,
    )

    assert result.status == "warning"
    assert result.warnings == ["Unknown column referenced: c.region"]


def test_unknown_schema_qualifier_is_flagged() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT id FROM marketing.customer",
        dialect="postgres",
        schema=_multi_schema(),
        validation_passed=True,
    )

    assert result.status == "warning"
    assert result.warnings == ["Unknown table referenced: marketing.customer"]


def test_ambiguous_bare_reference_warns_instead_of_passing_silently() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT id FROM customer",
        dialect="postgres",
        schema=_multi_schema(),
        validation_passed=True,
    )

    assert result.status == "warning"
    assert result.warnings == [
        "Ambiguous table referenced in multiple schemas: "
        "customer (person.customer, sales.customer)"
    ]


def test_unambiguous_bare_reference_still_resolves() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT customer_id FROM orders",
        dialect="postgres",
        schema=_multi_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []


def test_default_schema_table_stays_unqualified() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT note FROM audit",
        dialect="postgres",
        schema=_multi_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []
