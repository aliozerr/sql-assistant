"""Lightweight sqlglot-based SQL introspection helpers.

Extracted from query_pipeline_service so the table/column analysis used by both
the pipeline (memory context, traces) and the result-coverage service lives in
one place instead of the pipeline monolith.
"""

from __future__ import annotations

import sqlglot
from sqlglot import expressions as exp
from sqlglot.errors import ParseError

from sql_assistant.platform.models import DatabaseProviderType


def get_sqlglot_dialect(provider_type: DatabaseProviderType) -> str:
    """Map stored database provider types to sqlglot dialect names."""

    if provider_type == DatabaseProviderType.POSTGRESQL:
        return "postgres"
    if provider_type == DatabaseProviderType.MYSQL:
        return "mysql"
    if provider_type == DatabaseProviderType.MSSQL:
        return "tsql"
    if provider_type == DatabaseProviderType.SQLITE:
        return "sqlite"
    raise ValueError(f"Unsupported database provider: {provider_type.value}")


def _referenced_table_names(sql: str, dialect: str) -> set[str]:
    try:
        expression = sqlglot.parse_one(sql, read=dialect)
    except ParseError:
        return set()
    return {str(table.name) for table in expression.find_all(exp.Table) if table.name}


def _referenced_column_names(sql: str, dialect: str) -> set[str]:
    try:
        expression = sqlglot.parse_one(sql, read=dialect)
    except ParseError:
        return set()
    return {str(column.name) for column in expression.find_all(exp.Column) if column.name}


def _join_hints(sql: str, dialect: str) -> list[str]:
    """Return compact join/table hints from a SQL statement."""

    table_names = sorted(_referenced_table_names(sql, dialect))
    if len(table_names) < 2:
        return []
    return [" -> ".join(table_names)]


def _sql_equivalent_text(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return " ".join(left.casefold().split()) == " ".join(right.casefold().split())
