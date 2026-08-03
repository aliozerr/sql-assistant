from __future__ import annotations

import pytest

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.query.query_safety_service import evaluate_generated_sql_safety
from sql_assistant.sql.validator import validate_readonly_sql

# Statements whose only data source is a function call. Every one of these
# passed both the read-only validator and the schema safety analysis before the
# fix, because there is no table for either gate to check.
SOURCELESS_ATTACKS = [
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT PG_READ_FILE('/etc/passwd')",
    "SELECT pg_stat_file('/etc/passwd')",
    "SELECT pg_ls_dir('/')",
    "SELECT lo_import('/etc/passwd')",
    "SELECT convert_from(pg_read_binary_file('/etc/passwd'), 'utf8')",
    "SELECT * FROM dblink('host=evil', 'SELECT 1') AS t(x int)",
    "SELECT * FROM pg_ls_dir('/') AS f",
    "SELECT pg_read_server_files('/etc')",
    # A workspace's own privileged routine: on no deny list, but still reachable
    # with only the target role's privileges in the way.
    "SELECT secret_admin_routine()",
    "SELECT * FROM admin.secret_export()",
    "SELECT 1 UNION SELECT pg_stat_file('/etc/passwd')",
]

# Realistic analytics that must keep working.
LEGITIMATE_QUERIES = [
    "SELECT id, name FROM users",
    "SELECT country, SUM(revenue) FROM orders GROUP BY country",
    "SELECT c.name, SUM(o.total) AS revenue, "
    "RANK() OVER (ORDER BY SUM(o.total) DESC) AS rnk "
    "FROM orders o JOIN customers c ON c.id = o.customer_id "
    "WHERE o.created_at >= date_trunc('month', now()) "
    "GROUP BY c.name HAVING SUM(o.total) > 0 ORDER BY revenue DESC LIMIT 10",
    "WITH monthly AS (SELECT date_trunc('month', created_at) AS m, COUNT(*) AS n "
    "FROM orders GROUP BY 1) SELECT m, n, LAG(n) OVER (ORDER BY m) AS prev FROM monthly",
    "SELECT * FROM (SELECT id, ROW_NUMBER() OVER (PARTITION BY customer_id "
    "ORDER BY created_at DESC) AS rn FROM orders) t WHERE rn = 1",
    "SELECT COUNT(*) FROM orders WHERE created_at > current_date - INTERVAL '7 day'",
    # Table-less but harmless: no functions, or only recognized/allowlisted ones.
    "SELECT 1",
    "SELECT now()",
    "SELECT current_date",
    "SELECT generate_series(1, 10)",
    "SELECT CAST('1' AS INT), COALESCE(NULL, 1), NULLIF(1, 2)",
    "SELECT abs(-1), round(1.5), ceil(1.2), floor(1.8), upper('a'), length('abc')",
    "SELECT date_trunc('day', now()), to_char(now(), 'YYYY-MM'), age(now(), now())",
    "SELECT EXTRACT(YEAR FROM current_date)",
]


@pytest.mark.parametrize("sql", SOURCELESS_ATTACKS)
def test_function_only_statements_are_rejected(sql: str) -> None:
    result = validate_readonly_sql(sql, dialect="postgres")

    assert not result.is_valid, sql
    assert result.errors


@pytest.mark.parametrize("sql", LEGITIMATE_QUERIES)
def test_legitimate_analytics_still_pass(sql: str) -> None:
    result = validate_readonly_sql(sql, dialect="postgres")

    assert result.is_valid, f"{sql} -> {result.errors}"


def test_newly_denied_privileged_functions_are_rejected_next_to_a_real_table() -> None:
    """The deny list, not the table-less rule, covers a call beside a table read."""

    for call in (
        "pg_stat_file('/etc/passwd')",
        "lo_read(1, 1)",
        "dblink_send_query('c', 'SELECT 1')",
        "pg_promote()",
        "openrowset('a', 'b', 'c')",
    ):
        result = validate_readonly_sql(f"SELECT {call} FROM orders", dialect="postgres")
        assert not result.is_valid, call
        assert "Forbidden SQL function" in result.errors[0], call


def test_column_named_like_a_denied_function_is_not_blocked() -> None:
    """The deny list matches call names, not the first argument of a builtin."""

    result = validate_readonly_sql("SELECT CAST(sleep AS INT) FROM readings", dialect="postgres")

    assert result.is_valid, result.errors


def _schema() -> DatabaseSchemaMetadata:
    return DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="orders",
                schema_name=None,
                columns=[
                    DatabaseColumnMetadata(name="id", data_type="integer", is_nullable=False),
                    DatabaseColumnMetadata(name="total", data_type="numeric", is_nullable=True),
                ],
            )
        ]
    )


@pytest.mark.parametrize("sql", SOURCELESS_ATTACKS)
def test_schema_safety_gate_also_fails_closed(sql: str) -> None:
    """The schema gate no longer passes a statement it has no tables to check."""

    result = evaluate_generated_sql_safety(
        sql=sql,
        dialect="postgres",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status != "passed", sql
    assert result.warnings


def test_schema_safety_gate_still_passes_a_normal_query() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT id, total FROM orders",
        dialect="postgres",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []


def test_schema_safety_gate_still_passes_a_table_less_safe_query() -> None:
    result = evaluate_generated_sql_safety(
        sql="SELECT now(), generate_series(1, 3)",
        dialect="postgres",
        schema=_schema(),
        validation_passed=True,
    )

    assert result.status == "passed"
    assert result.warnings == []
