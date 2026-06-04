from __future__ import annotations

from dataclasses import dataclass, field
from typing import cast

import sqlglot
from sqlglot import exp

from sql_assistant.platform.database_metadata_service import DatabaseSchemaMetadata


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
        expression = cast(exp.Expression, sqlglot.parse_one(sql, read=dialect))
    except sqlglot.errors.ParseError as error:
        return QuerySafetyCheckResult(
            status="failed",
            checks={
                "validation_passed": True,
                "schema_references_known": False,
                "dialect_available": bool(dialect),
            },
            warnings=[f"SQL parse failed during safety check: {error}"],
        )

    warnings = _schema_reference_warnings(expression, schema)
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
    expression: exp.Expression,
    schema: DatabaseSchemaMetadata,
) -> list[str]:
    schema_tables = {table.name.lower(): table for table in schema.tables}
    table_aliases: dict[str, str] = {}
    output_aliases = _select_output_aliases(expression)
    referenced_table_names: set[str] = set()
    warnings: list[str] = []

    for table_expression in expression.find_all(exp.Table):
        table_name = table_expression.name
        table_key = table_name.lower()
        referenced_table_names.add(table_key)
        alias = table_expression.alias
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
    for column_expression in expression.find_all(exp.Column):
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
            if column_name.lower() in output_aliases:
                continue
            warnings.append(f"Unknown unqualified column referenced: {column_name}")

    return sorted(set(warnings))


def _select_output_aliases(expression: exp.Expression) -> set[str]:
    """Return SELECT output aliases that may be referenced by ORDER BY clauses."""

    aliases: set[str] = set()
    for select_expression in expression.find_all(exp.Select):
        for projection in select_expression.expressions:
            alias = projection.alias_or_name
            if alias and isinstance(projection, exp.Alias):
                aliases.add(alias.lower())
    return aliases
