from __future__ import annotations

from dataclasses import dataclass, field

from sqlglot import parse_one
from sqlglot.errors import ParseError
from sqlglot.expressions import (
    CTE,
    Alias,
    Column,
    Expression,
    Order,
    Select,
    Subquery,
    Table,
)

from sql_assistant.platform.metadata.database_metadata_service import DatabaseSchemaMetadata


@dataclass(frozen=True)
class QuerySafetyCheckResult:
    """Deterministic safety and schema-alignment signal for generated SQL."""

    status: str
    checks: dict[str, bool]
    warnings: list[str] = field(default_factory=list)


def evaluate_generated_sql_safety(
    *,
    sql: str,
    dialect: str,
    schema: DatabaseSchemaMetadata,
    validation_passed: bool,
) -> QuerySafetyCheckResult:
    """Evaluate deterministic judge signals without blocking the query result."""

    if not validation_passed:
        return QuerySafetyCheckResult(
            status="skipped",
            checks={
                "validation_passed": False,
                "schema_references_known": False,
                "dialect_available": bool(dialect),
            },
            warnings=["SQL validation did not pass."],
        )

    try:
        parsed_expression = parse_one(sql, read=dialect)
    except ParseError as error:
        return QuerySafetyCheckResult(
            status="failed",
            checks={
                "validation_passed": True,
                "schema_references_known": False,
                "dialect_available": bool(dialect),
            },
            warnings=[f"SQL parse failed during safety check: {error}"],
        )
    if not isinstance(parsed_expression, Expression):
        return QuerySafetyCheckResult(
            status="failed",
            checks={
                "validation_passed": True,
                "schema_references_known": False,
                "dialect_available": bool(dialect),
            },
            warnings=["SQL parse returned an unsupported expression."],
        )

    warnings = _schema_reference_warnings(parsed_expression, schema)
    checks = {
        "validation_passed": True,
        "schema_references_known": not warnings,
        "dialect_available": bool(dialect),
    }
    return QuerySafetyCheckResult(
        status="passed" if not warnings else "warning",
        checks=checks,
        warnings=warnings,
    )


def serialize_query_safety_metadata(result: QuerySafetyCheckResult) -> dict[str, object]:
    """Serialize query safety result for assistant message metadata."""

    return {
        "status": result.status,
        "checks": result.checks,
        "warnings": result.warnings,
    }


def _schema_reference_warnings(
    expression: Expression,
    schema: DatabaseSchemaMetadata,
) -> list[str]:
    schema_tables = {table.name.lower(): table for table in schema.tables}
    cte_columns = _cte_output_columns(expression)
    derived_table_columns = _derived_table_output_columns(expression)
    table_aliases: dict[str, str] = {}
    output_aliases = _select_output_aliases(expression)
    referenced_table_names: set[str] = set()
    warnings: list[str] = []

    for table_expression in expression.find_all(Table):
        table_name = table_expression.name
        table_key = table_name.lower()
        alias = table_expression.alias
        if table_key in cte_columns:
            # A CTE referenced with an alias (FROM ProductSales ps) must map the
            # alias to the CTE so qualified references like ps.CategoryID resolve.
            if alias:
                table_aliases[alias.lower()] = table_key
            table_aliases[table_key] = table_key
            continue
        referenced_table_names.add(table_key)
        if alias:
            table_aliases[alias.lower()] = table_key
        table_aliases[table_key] = table_key
        if table_key not in schema_tables:
            warnings.append(f"Unknown table referenced: {table_name}")

    referenced_tables = [
        schema_tables[table_name]
        for table_name in referenced_table_names
        if table_name in schema_tables
    ]
    for column_expression in expression.find_all(Column):
        column_name = column_expression.name
        if column_name == "*":
            continue
        table_reference = column_expression.table
        if table_reference:
            resolved_table_name = table_aliases.get(table_reference.lower())
            if resolved_table_name is None:
                warnings.append(
                    f"Unknown table or alias referenced for column: {table_reference}.{column_name}"
                )
                continue
            if resolved_table_name in cte_columns:
                if column_name.lower() not in cte_columns[resolved_table_name]:
                    warnings.append(
                        f"Unknown column referenced: {table_reference}.{column_name}"
                    )
                continue
            table_metadata = schema_tables.get(resolved_table_name)
            if table_metadata is None:
                continue
            if column_name.lower() not in {
                column.name.lower() for column in table_metadata.columns
            }:
                warnings.append(
                    f"Unknown column referenced: {table_reference}.{column_name}"
                )
            continue

        if referenced_tables and not any(
            column_name.lower() in {column.name.lower() for column in table.columns}
            for table in referenced_tables
        ):
            if _is_order_by_output_alias(column_expression, output_aliases):
                continue
            if any(column_name.lower() in columns for columns in cte_columns.values()):
                continue
            # Columns projected by a derived-table subquery (including window aliases
            # such as ROW_NUMBER() AS rn) are valid references in the outer query.
            if column_name.lower() in derived_table_columns:
                continue
            warnings.append(f"Unknown unqualified column referenced: {column_name}")

    return sorted(set(warnings))


def _cte_output_columns(expression: Expression) -> dict[str, set[str]]:
    """Return CTE names and their declared or projected output columns."""

    cte_columns: dict[str, set[str]] = {}
    for cte_expression in expression.find_all(CTE):
        cte_name = cte_expression.alias
        if not cte_name:
            continue
        columns: set[str] = set()
        alias_columns = getattr(cte_expression.args.get("alias"), "columns", None)
        if alias_columns:
            columns.update(
                column.name.lower()
                for column in alias_columns
                if getattr(column, "name", None)
            )
        cte_query = cte_expression.this
        if isinstance(cte_query, Select):
            for projection in cte_query.expressions:
                alias_or_name = projection.alias_or_name
                if alias_or_name:
                    columns.add(alias_or_name.lower())
        cte_columns[cte_name.lower()] = columns
    return cte_columns


def _derived_table_output_columns(expression: Expression) -> set[str]:
    """Return columns projected by derived-table subqueries (FROM (...) alias).

    These include window-function aliases such as ``ROW_NUMBER() OVER (...) AS rn``
    that are valid references in the enclosing query but are not base columns.
    """

    columns: set[str] = set()
    for subquery in expression.find_all(Subquery):
        inner = subquery.this
        if not isinstance(inner, Select):
            continue
        for projection in inner.expressions:
            alias_or_name = projection.alias_or_name
            if alias_or_name and alias_or_name != "*":
                columns.add(alias_or_name.lower())
    return columns


def _select_output_aliases(expression: Expression) -> set[str]:
    """Return SELECT output aliases that may be referenced by ORDER BY clauses."""

    aliases: set[str] = set()
    for select_expression in expression.find_all(Select):
        for projection in select_expression.expressions:
            alias = projection.alias_or_name
            if alias and isinstance(projection, Alias):
                aliases.add(alias.lower())
    return aliases


def _is_order_by_output_alias(
    column_expression: Column,
    output_aliases: set[str],
) -> bool:
    """Return whether a column reference is a valid ORDER BY output alias."""

    if column_expression.name.lower() not in output_aliases:
        return False

    current = getattr(column_expression, "parent", None)
    while current is not None:
        if isinstance(current, Order):
            return True
        current = getattr(current, "parent", None)
    return False
