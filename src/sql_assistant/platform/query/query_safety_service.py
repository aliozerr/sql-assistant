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

from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
    qualified_table_name,
)
from sql_assistant.sql.validator import unsafe_sourceless_functions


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
    """Warn about table/column references the schema metadata cannot account for.

    Tables are keyed by their addressable name — ``schema.table`` outside the
    connection's default schema, the bare name inside it — so ``sales.customer``
    and ``person.customer`` are checked as the distinct tables they are. A bare
    reference that matches exactly one schema still resolves; one that matches
    several is reported as ambiguous instead of silently passing.
    """

    # A statement with no table reference has nothing for the checks below to
    # analyse, so it would otherwise pass this gate by default. Reuse the
    # validator's rule and fail closed instead: a table-less statement is only
    # safe when every function it calls is known-safe.
    sourceless_functions = unsafe_sourceless_functions(expression)
    if sourceless_functions:
        return [
            "Query reads no known table and calls unrecognized function(s): "
            f"{', '.join(sourceless_functions)}"
        ]

    tables_by_key = {qualified_table_name(table).lower(): table for table in schema.tables}
    keys_by_table_name: dict[str, list[str]] = {}
    for key, table in tables_by_key.items():
        keys_by_table_name.setdefault(table.name.lower(), []).append(key)

    cte_columns = _cte_output_columns(expression)
    derived_table_columns = _derived_table_output_columns(expression)
    table_references: dict[str, set[str]] = {}
    cte_references: dict[str, set[str]] = {}
    # References to tables that are not in the schema: already reported once as
    # an unknown table, so their columns must not be reported a second time.
    unresolved_references: set[str] = set()
    output_aliases = _select_output_aliases(expression)
    referenced_table_keys: set[str] = set()
    warnings: list[str] = []

    for table_expression in expression.find_all(Table):
        table_name = table_expression.name
        table_key = table_name.lower()
        schema_reference = (table_expression.db or "").lower()
        alias = (table_expression.alias or "").lower()
        references = {reference for reference in (alias, table_key) if reference}
        if not schema_reference and table_key in cte_columns:
            # A CTE referenced with an alias (FROM ProductSales ps) must map the
            # alias to the CTE so qualified references like ps.CategoryID resolve.
            for reference in references:
                cte_references.setdefault(reference, set()).add(table_key)
            continue
        if schema_reference:
            references.add(f"{schema_reference}.{table_key}")
        resolved_keys, warning = _resolve_table_reference(
            table_name,
            schema_reference,
            tables_by_key=tables_by_key,
            keys_by_table_name=keys_by_table_name,
        )
        if warning is not None:
            warnings.append(warning)
        if not resolved_keys:
            unresolved_references.update(references)
            continue
        referenced_table_keys.update(resolved_keys)
        for reference in references:
            table_references.setdefault(reference, set()).update(resolved_keys)

    referenced_tables = [tables_by_key[table_key] for table_key in sorted(referenced_table_keys)]
    for column_expression in expression.find_all(Column):
        column_name = column_expression.name
        if column_name == "*":
            continue
        table_reference = column_expression.table
        if table_reference:
            reference_key = table_reference.lower()
            if reference_key in unresolved_references:
                continue
            known_columns = _known_columns_for_reference(
                reference_key,
                table_references=table_references,
                cte_references=cte_references,
                cte_columns=cte_columns,
                tables_by_key=tables_by_key,
            )
            if known_columns is None:
                warnings.append(
                    f"Unknown table or alias referenced for column: {table_reference}.{column_name}"
                )
                continue
            if column_name.lower() not in known_columns:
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


def _resolve_table_reference(
    table_name: str,
    schema_reference: str,
    *,
    tables_by_key: dict[str, DatabaseTableMetadata],
    keys_by_table_name: dict[str, list[str]],
) -> tuple[set[str], str | None]:
    """Resolve one table reference to schema keys plus an optional warning.

    A qualified reference resolves to that schema's table. It also resolves to a
    default-schema table of the same name, because the metadata deliberately
    does not record what the default schema is called, so ``public.orders``
    cannot be told apart from any other qualifier for an unqualified ``orders``.
    A bare reference resolves when exactly one schema owns that name; when
    several do, it stays ambiguous and every candidate is reported so the caller
    treats the union of their columns as known.
    """

    table_key = table_name.lower()
    candidate_keys = keys_by_table_name.get(table_key, [])
    if schema_reference:
        qualified_key = f"{schema_reference}.{table_key}"
        if qualified_key in tables_by_key:
            return {qualified_key}, None
        if table_key in tables_by_key:
            return {table_key}, None
        return set(), f"Unknown table referenced: {schema_reference}.{table_name}"
    if not candidate_keys:
        return set(), f"Unknown table referenced: {table_name}"
    if len(candidate_keys) > 1:
        return (
            set(candidate_keys),
            "Ambiguous table referenced in multiple schemas: "
            f"{table_name} ({', '.join(sorted(candidate_keys))})",
        )
    return set(candidate_keys), None


def _known_columns_for_reference(
    reference_key: str,
    *,
    table_references: dict[str, set[str]],
    cte_references: dict[str, set[str]],
    cte_columns: dict[str, set[str]],
    tables_by_key: dict[str, DatabaseTableMetadata],
) -> set[str] | None:
    """Return the columns a table/alias reference may expose, or None if unknown."""

    resolved_tables = table_references.get(reference_key)
    resolved_ctes = cte_references.get(reference_key)
    if resolved_tables is None and resolved_ctes is None:
        return None
    known_columns: set[str] = set()
    for cte_name in resolved_ctes or ():
        known_columns.update(cte_columns.get(cte_name, set()))
    for table_key in resolved_tables or ():
        known_columns.update(column.name.lower() for column in tables_by_key[table_key].columns)
    return known_columns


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
