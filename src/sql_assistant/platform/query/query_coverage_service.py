"""Deterministic result-coverage evaluation for broad-scope questions.

Extracted from query_pipeline_service: for questions that ask about "all"/"every"
entities, this estimates whether a row-limited result likely missed rows by
comparing the returned row count to candidate base-table counts.
"""

from __future__ import annotations

from sql_assistant.core.config import Settings
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseSchemaMetadata,
    build_table_lookup,
    qualified_foreign_key_target,
    qualified_table_name,
)
from sql_assistant.platform.models import DatabaseConnection
from sql_assistant.platform.query.query_execution_service import count_readonly_rows
from sql_assistant.platform.query.query_sql_analysis import _referenced_table_names

COVERAGE_MAX_CANDIDATE_TABLES = 5


def evaluate_result_coverage(
    *,
    question: str,
    sql: str,
    schema: DatabaseSchemaMetadata,
    database_connection: DatabaseConnection,
    settings: Settings,
    dialect: str,
    execution_metadata: dict[str, object],
) -> dict[str, object]:
    """Return deterministic metadata for broad-scope result coverage checks."""

    row_count = _integer_execution_metadata(execution_metadata, "row_count")
    row_limit = _integer_execution_metadata(execution_metadata, "row_limit")
    if not _has_broad_scope_intent(question):
        return _result_coverage_metadata("not_run", row_count=row_count, row_limit=row_limit)
    if row_count is None or row_limit is None:
        return _result_coverage_metadata(
            "not_run",
            row_count=row_count,
            row_limit=row_limit,
            warnings=["Result coverage could not be evaluated without execution counts."],
        )
    if row_count >= row_limit:
        return _result_coverage_metadata(
            "passed",
            row_count=row_count,
            row_limit=row_limit,
            warnings=["Result reached the configured row limit and may be capped."],
        )

    candidate_tables = _coverage_candidate_tables(
        sql=sql,
        schema=schema,
        dialect=dialect,
        result_columns=_string_list_execution_metadata(execution_metadata, "columns"),
    )[:COVERAGE_MAX_CANDIDATE_TABLES]
    # Count all candidate tables over a single shared engine rather than opening
    # and disposing one engine per table inside the latency-sensitive path.
    table_counts = count_readonly_rows(
        database_connection,
        settings,
        count_sql_by_table={
            table_name: (
                "SELECT COUNT(*) AS row_count FROM "
                f"{_quote_qualified_identifier(table_name, dialect)}"
            )
            for table_name in candidate_tables
        },
        timeout_seconds=settings.query_execution_timeout_seconds,
    )
    warnings: list[str] = []
    for table_name in candidate_tables:
        total_rows = table_counts.get(table_name)
        if total_rows is None:
            continue
        if total_rows > row_count:
            warnings.append(
                f"Result may not cover every {table_name} row; "
                f"{table_name} has {total_rows} rows but the query returned {row_count} rows."
            )

    status = "warning" if warnings else "passed"
    return _result_coverage_metadata(
        status,
        row_count=row_count,
        row_limit=row_limit,
        candidate_tables=candidate_tables,
        table_counts=table_counts,
        warnings=warnings,
    )


def _has_broad_scope_intent(question: str) -> bool:
    normalized_question = question.casefold()
    ranking_terms = (
        "top",
        "highest",
        "lowest",
        "most",
        "least",
        "best",
        "en çok",
        "en fazla",
        "en yüksek",
        "en düşük",
        "en az",
    )
    if any(term in normalized_question for term in ranking_terms):
        return False
    broad_terms = ("all", "each", "every", "her", "tüm", "bütün", "tamamı")
    return any(term in normalized_question for term in broad_terms)


def _coverage_candidate_tables(
    *,
    sql: str,
    schema: DatabaseSchemaMetadata,
    dialect: str,
    result_columns: list[str],
) -> list[str]:
    referenced_tables = _referenced_table_names(sql, dialect)
    if not referenced_tables or not result_columns:
        return []

    result_column_names = {_normalize_identifier(column) for column in result_columns}
    # Accepts qualified and bare references alike, so a table in a named schema
    # is still found whether or not the statement qualified it.
    schema_tables = build_table_lookup(schema.tables)
    candidates: set[str] = set()
    for table_name in referenced_tables:
        table = schema_tables.get(_normalize_identifier(table_name))
        if table is None:
            continue
        if any(
            _normalize_identifier(column) in result_column_names
            for column in table.primary_key_columns
        ):
            candidates.add(qualified_table_name(table))
        for foreign_key in table.foreign_keys:
            if all(
                _normalize_identifier(column) in result_column_names
                for column in foreign_key.constrained_columns
            ):
                referred_table = qualified_foreign_key_target(foreign_key)
                if referred_table is not None and referred_table.casefold() in schema_tables:
                    candidates.add(referred_table)

    return sorted(candidates)


def _quote_qualified_identifier(identifier: str, dialect: str) -> str:
    """Quote each part of a possibly schema-qualified name for a count query.

    Candidate names are built from schema metadata, so a dot is always the
    schema separator and each part is quoted on its own — quoting the whole
    string would ask for a table literally named ``sales.customer``.
    """

    return ".".join(_quote_identifier(part, dialect) for part in identifier.split("."))


def _quote_identifier(identifier: str, dialect: str) -> str:
    escaped_identifier = identifier.replace('"', '""')
    if dialect == "mysql":
        return f"`{identifier.replace('`', '``')}`"
    if dialect == "tsql":
        return f"[{identifier.replace(']', ']]')}]"
    return f'"{escaped_identifier}"'


def _normalize_identifier(identifier: str) -> str:
    return identifier.casefold().strip('"`[]')


def _result_coverage_metadata(
    status: str,
    *,
    row_count: int | None,
    row_limit: int | None,
    candidate_tables: list[str] | None = None,
    table_counts: dict[str, int] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, object]:
    return {
        "status": status,
        "mode": "deterministic",
        "row_count": row_count,
        "row_limit": row_limit,
        "candidate_tables": candidate_tables or [],
        "table_counts": table_counts or {},
        "warnings": warnings or [],
    }


def _integer_execution_metadata(metadata: dict[str, object], key: str) -> int | None:
    value = metadata.get(key)
    return value if isinstance(value, int) else None


def _string_list_execution_metadata(metadata: dict[str, object], key: str) -> list[str]:
    value = metadata.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
