"""Provable-answerability linter for text-to-SQL evaluation datasets.

Root cause 5 in the Wave-2 roadmap: dataset questions must be *provably* answerable
against the pinned source database, with objective (SQL-derived) difficulty tiers —
no out-of-range literals like "1997 sales" against a database whose data spans a
different range, and no hand-waved difficulty labels. This module enforces that.

It has two layers so continuous integration can run the deterministic half without
provisioning a database:

* **Static rules** (no DB) — gold SQL parses via sqlglot for the dataset's dialect;
  it is read-only; the *declared* difficulty equals the difficulty *computed* from
  the SQL (:mod:`sql_assistant.evaluation.difficulty`); every ``categories`` tag is
  in the allowed set; ``expects_empty`` and the ``empty-result`` category agree; and
  the dataset carries a ``schema_hash``.
* **Execution rules** (require a live DB URL) — gold SQL executes and returns rows
  unless the case is ``expects_empty``; WHERE literals fall inside the observed
  min/max range of their column (best-effort, reported as warnings); and the live
  database's structural schema hash matches the dataset's pinned ``schema_hash``.

The core linting functions take injected callables for execution and range probing
so they are unit-testable without a database; :func:`main` wires the real database.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import cast

import sqlglot
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlglot import expressions as exp
from sqlglot.errors import ParseError

from sql_assistant.evaluation.dataset import (
    DATASETS_DIR,
    Text2SqlCase,
    Text2SqlDataset,
    load_text2sql_dataset,
)
from sql_assistant.evaluation.difficulty import DifficultyError, analyze_sql
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseSchemaMetadata,
    discover_schema_metadata_from_engine,
)
from sql_assistant.platform.metadata.schema_snapshot_service import (
    hash_schema_json,
    serialize_database_schema_metadata,
)
from sql_assistant.sql.validator import validate_readonly_sql

GOLDEN_DATASET_FILE = "pagila_golden_text2sql.json"

# The closed set of semantic category tags a case's ``categories`` may use.
ALLOWED_CATEGORIES = frozenset(
    {
        "aggregation",
        "time-series",
        "top-n",
        "ratio",
        "negation",
        "empty-result",
        "clarification-expected",
    }
)

_EMPTY_RESULT_CATEGORY = "empty-result"

# Dataset dialect strings mapped to sqlglot dialect names.
_SQLGLOT_DIALECTS = {
    "postgresql": "postgres",
    "postgres": "postgres",
    "sqlite": "sqlite",
    "mysql": "mysql",
    "mssql": "tsql",
    "tsql": "tsql",
}

# Rows fetched per case to prove non-emptiness (a small preview is enough).
_EXECUTION_PROBE_ROWS = 5
_STATEMENT_TIMEOUT_MS = 15000

# A callable that runs read-only SQL and returns up to a few result rows, or raises.
RowExecutor = Callable[[str], "list[dict[str, object]]"]
# A callable that returns the (min, max) of a table.column, or ``None`` when it
# cannot be cheaply probed.
MinMaxProbe = Callable[[str, str], "tuple[object, object] | None"]


class Severity(StrEnum):
    """Whether a failed rule fails the dataset (error) or is advisory (warning)."""

    ERROR = "error"
    WARNING = "warning"


@dataclass(frozen=True)
class RuleResult:
    """The outcome of a single linter rule for one case (or the whole dataset)."""

    rule: str
    passed: bool
    severity: Severity
    message: str

    @property
    def is_blocking(self) -> bool:
        return not self.passed and self.severity is Severity.ERROR


def _ok(rule: str, message: str) -> RuleResult:
    return RuleResult(rule=rule, passed=True, severity=Severity.ERROR, message=message)


def _error(rule: str, message: str) -> RuleResult:
    return RuleResult(rule=rule, passed=False, severity=Severity.ERROR, message=message)


def _warn(rule: str, message: str) -> RuleResult:
    return RuleResult(rule=rule, passed=False, severity=Severity.WARNING, message=message)


@dataclass(frozen=True)
class CaseLintReport:
    """All rule results for one case."""

    case_id: str
    results: tuple[RuleResult, ...]

    @property
    def ok(self) -> bool:
        return not any(result.is_blocking for result in self.results)

    @property
    def errors(self) -> tuple[RuleResult, ...]:
        return tuple(r for r in self.results if r.is_blocking)

    @property
    def warnings(self) -> tuple[RuleResult, ...]:
        return tuple(r for r in self.results if not r.passed and r.severity is Severity.WARNING)


@dataclass(frozen=True)
class DatasetLintReport:
    """The full linting outcome for a dataset."""

    dataset_file: str
    executed: bool
    dataset_results: tuple[RuleResult, ...] = ()
    cases: tuple[CaseLintReport, ...] = ()

    @property
    def ok(self) -> bool:
        dataset_ok = not any(result.is_blocking for result in self.dataset_results)
        return dataset_ok and all(case.ok for case in self.cases)

    @property
    def error_count(self) -> int:
        dataset_errors = sum(1 for r in self.dataset_results if r.is_blocking)
        return dataset_errors + sum(len(case.errors) for case in self.cases)

    @property
    def warning_count(self) -> int:
        dataset_warnings = sum(
            1 for r in self.dataset_results if not r.passed and r.severity is Severity.WARNING
        )
        return dataset_warnings + sum(len(case.warnings) for case in self.cases)


def sqlglot_dialect_for(dataset_dialect: str) -> str:
    """Map a dataset ``dialect`` string to a sqlglot dialect name."""

    return _SQLGLOT_DIALECTS.get(dataset_dialect.casefold(), dataset_dialect.casefold())


# --------------------------------------------------------------------------- #
# Static (no-database) rules
# --------------------------------------------------------------------------- #


def lint_case_static(case: Text2SqlCase, *, sqlglot_dialect: str) -> list[RuleResult]:
    """Run every deterministic rule that needs no database access."""

    results: list[RuleResult] = []

    parsed: exp.Expression | None
    try:
        parsed = cast(exp.Expression, sqlglot.parse_one(case.canonical_sql, read=sqlglot_dialect))
        results.append(_ok("parse", f"parses as {sqlglot_dialect}"))
    except ParseError as error:
        parsed = None
        results.append(_error("parse", f"gold SQL does not parse as {sqlglot_dialect}: {error}"))

    validation = validate_readonly_sql(case.canonical_sql, dialect=sqlglot_dialect)
    if validation.is_valid:
        results.append(_ok("read_only", "gold SQL is read-only"))
    else:
        results.append(
            _error("read_only", f"gold SQL is not read-only: {'; '.join(validation.errors)}")
        )

    results.append(_categories_rule(case))
    results.append(_empty_result_consistency_rule(case))

    if parsed is not None:
        results.append(_difficulty_rule(case, sqlglot_dialect=sqlglot_dialect))

    return results


def _categories_rule(case: Text2SqlCase) -> RuleResult:
    unknown = [category for category in case.categories if category not in ALLOWED_CATEGORIES]
    if unknown:
        allowed = ", ".join(sorted(ALLOWED_CATEGORIES))
        return _error(
            "categories",
            f"unknown categor{'ies' if len(unknown) > 1 else 'y'} {unknown!r}; allowed: {allowed}",
        )
    return _ok("categories", "all categories are in the allowed set")


def _empty_result_consistency_rule(case: Text2SqlCase) -> RuleResult:
    tagged_empty = _EMPTY_RESULT_CATEGORY in case.categories
    if case.expects_empty and not tagged_empty:
        return _error(
            "empty_result_consistency",
            "expects_empty is set but the 'empty-result' category is missing",
        )
    if tagged_empty and not case.expects_empty:
        return _error(
            "empty_result_consistency",
            "category 'empty-result' is set but expects_empty is not true",
        )
    return _ok("empty_result_consistency", "expects_empty and 'empty-result' category agree")


def _difficulty_rule(case: Text2SqlCase, *, sqlglot_dialect: str) -> RuleResult:
    try:
        signals = analyze_sql(case.canonical_sql, dialect=sqlglot_dialect)
    except DifficultyError as error:
        return _error("difficulty", f"could not classify difficulty: {error}")
    computed = signals.tier
    if computed is case.difficulty:
        return _ok(
            "difficulty", f"declared '{case.difficulty}' matches computed ({signals.reason})"
        )
    return _error(
        "difficulty",
        f"declared '{case.difficulty}' but SQL computes '{computed}' ({signals.reason})",
    )


# --------------------------------------------------------------------------- #
# Execution (database-backed) rules
# --------------------------------------------------------------------------- #


def lint_case_execution(
    case: Text2SqlCase,
    *,
    sqlglot_dialect: str,
    execute: RowExecutor,
    probe_minmax: MinMaxProbe | None = None,
) -> list[RuleResult]:
    """Run the rules that require executing gold SQL against the target database."""

    results: list[RuleResult] = [_execution_rule(case, execute=execute)]
    if probe_minmax is not None:
        results.extend(
            _literal_range_rules(case, sqlglot_dialect=sqlglot_dialect, probe=probe_minmax)
        )
    return results


def _execution_rule(case: Text2SqlCase, *, execute: RowExecutor) -> RuleResult:
    try:
        rows = execute(case.canonical_sql)
    except Exception as error:  # noqa: BLE001 - surface any driver/SQL error as a lint failure
        return _error("execute", f"gold SQL failed to execute: {type(error).__name__}: {error}")
    if case.expects_empty and rows:
        return _error(
            "execute",
            f"declared expects_empty but the gold SQL returned {len(rows)}+ row(s)",
        )
    if not case.expects_empty and not rows:
        return _error(
            "execute",
            "gold SQL returned no rows (tag the case 'expects_empty' if that is intended)",
        )
    if case.expects_empty:
        return _ok("execute", "gold SQL returned no rows (as expected)")
    return _ok("execute", "gold SQL returned rows")


@dataclass(frozen=True)
class _WhereLiteral:
    """A column compared to a literal in a WHERE clause."""

    table: str
    column: str
    value: str
    is_string: bool


def _literal_range_rules(
    case: Text2SqlCase, *, sqlglot_dialect: str, probe: MinMaxProbe
) -> list[RuleResult]:
    """Best-effort WHERE-literal range checks, with an explicit coverage summary.

    Out-of-range literals are reported as (non-blocking) warnings rather than
    errors: the extraction cannot see operator direction or intent, and a truly
    unanswerable literal already fails the blocking non-empty execution rule. The
    trailing summary makes the best-effort coverage visible instead of silent.
    """

    try:
        expression = cast(
            exp.Expression, sqlglot.parse_one(case.canonical_sql, read=sqlglot_dialect)
        )
    except ParseError:
        return []

    literals = _where_literals(expression)
    checked = 0
    skipped = 0
    results: list[RuleResult] = []
    for literal in literals:
        try:
            bounds = probe(literal.table, literal.column)
        except Exception:  # noqa: BLE001 - range probing is best-effort, never fatal
            bounds = None
        if bounds is None:
            skipped += 1
            continue
        low, high = bounds
        out_of_range = _literal_out_of_range(literal.value, low, high)
        if out_of_range is None:
            skipped += 1
            continue
        checked += 1
        if out_of_range:
            results.append(
                _warn(
                    "literal_range",
                    f"WHERE literal {literal.value!r} is outside the observed range "
                    f"[{low}, {high}] of {literal.table}.{literal.column}",
                )
            )
    results.append(
        _ok(
            "literal_range_coverage",
            f"range-checked {checked} WHERE literal(s), "
            f"skipped {skipped} (unprobeable column or non-numeric/date literal)",
        )
    )
    return results


def _alias_to_table(expression: exp.Expression) -> dict[str, str]:
    """Map each source's alias (and its own name) to its base table name."""

    mapping: dict[str, str] = {}
    for table in expression.find_all(exp.Table):
        name = table.name
        if not name:
            continue
        mapping[name] = name
        alias = table.alias
        if alias:
            mapping[alias] = name
    return mapping


def _where_literals(expression: exp.Expression) -> list[_WhereLiteral]:
    """Extract ``column <op> literal`` pairs from WHERE clauses (best-effort)."""

    alias_map = _alias_to_table(expression)
    table_names = {table.name for table in expression.find_all(exp.Table) if table.name}
    sole_table = next(iter(table_names)) if len(table_names) == 1 else None

    literals: list[_WhereLiteral] = []
    for where in expression.find_all(exp.Where):
        comparisons: list[exp.Expression] = []
        for node_type in (exp.EQ, exp.GT, exp.GTE, exp.LT, exp.LTE, exp.NEQ, exp.Between):
            comparisons.extend(where.find_all(node_type))
        for node in comparisons:
            column = node.find(exp.Column)
            if column is None:
                continue
            table = _resolve_table(column, alias_map, sole_table)
            if table is None:
                continue
            for value in node.find_all(exp.Literal):
                literals.append(
                    _WhereLiteral(
                        table=table,
                        column=column.name,
                        value=str(value.this),
                        is_string=bool(value.args.get("is_string")),
                    )
                )
    return literals


def _resolve_table(
    column: exp.Column, alias_map: dict[str, str], sole_table: str | None
) -> str | None:
    qualifier = column.table
    if qualifier:
        return alias_map.get(qualifier)
    return sole_table


def _literal_out_of_range(value: str, low: object, high: object) -> bool | None:
    """Whether ``value`` falls outside ``[low, high]``; ``None`` when uncheckable."""

    number = _as_float(value)
    if number is not None:
        low_number, high_number = _as_float(low), _as_float(high)
        if low_number is not None and high_number is not None:
            return number < low_number or number > high_number
    literal_date = _as_date(value)
    if literal_date is not None:
        low_date, high_date = _as_date(low), _as_date(high)
        if low_date is not None and high_date is not None:
            return literal_date < low_date or literal_date > high_date
    return None


def _as_float(value: object) -> float | None:
    try:
        return float(str(value).strip())
    except (TypeError, ValueError):
        return None


def _as_date(value: object) -> date | None:
    text_value = str(value).strip()[:10]
    try:
        return date.fromisoformat(text_value)
    except ValueError:
        return None


# --------------------------------------------------------------------------- #
# Dataset-level rules and orchestration
# --------------------------------------------------------------------------- #


def _schema_hash_rules(
    dataset: Text2SqlDataset, *, live_schema_hash: str | None
) -> list[RuleResult]:
    results: list[RuleResult] = []
    if dataset.schema_hash:
        results.append(_ok("schema_hash_present", "dataset pins a schema_hash"))
    else:
        results.append(
            _error(
                "schema_hash_present",
                "dataset does not pin a 'schema_hash' (add one so drift is detectable)",
            )
        )
    if live_schema_hash is not None and dataset.schema_hash:
        if live_schema_hash == dataset.schema_hash:
            results.append(_ok("schema_hash_match", "pinned schema_hash matches the live database"))
        else:
            results.append(
                _error(
                    "schema_hash_match",
                    "schema drift: pinned schema_hash "
                    f"{dataset.schema_hash[:12]}… != live {live_schema_hash[:12]}…",
                )
            )
    return results


def lint_dataset(
    dataset: Text2SqlDataset,
    *,
    dataset_file: str,
    execute: RowExecutor | None = None,
    probe_minmax: MinMaxProbe | None = None,
    live_schema_hash: str | None = None,
) -> DatasetLintReport:
    """Lint a dataset; run execution rules only when ``execute`` is provided."""

    sqlglot_dialect = sqlglot_dialect_for(dataset.dialect)
    dataset_results = _schema_hash_rules(dataset, live_schema_hash=live_schema_hash)

    case_reports: list[CaseLintReport] = []
    for case in dataset.cases:
        results = lint_case_static(case, sqlglot_dialect=sqlglot_dialect)
        if execute is not None:
            results.extend(
                lint_case_execution(
                    case,
                    sqlglot_dialect=sqlglot_dialect,
                    execute=execute,
                    probe_minmax=probe_minmax,
                )
            )
        case_reports.append(CaseLintReport(case_id=case.id, results=tuple(results)))

    return DatasetLintReport(
        dataset_file=dataset_file,
        executed=execute is not None,
        dataset_results=tuple(dataset_results),
        cases=tuple(case_reports),
    )


# --------------------------------------------------------------------------- #
# Live database helpers (used by the CLI)
# --------------------------------------------------------------------------- #


def introspect_live_schema(engine: Engine) -> DatabaseSchemaMetadata:
    """Discover the live schema, reusing the app's multi-schema introspection.

    Shares one code path with connection discovery so the linter's live schema
    hash is comparable to the hash a stored snapshot would produce.
    """

    return discover_schema_metadata_from_engine(engine, sample_values=False)


def compute_live_schema_hash(engine: Engine) -> str:
    """Return the structural schema hash of the live database."""

    return hash_schema_json(serialize_database_schema_metadata(introspect_live_schema(engine)))


def _make_executor(engine: Engine, *, is_postgres: bool) -> RowExecutor:
    def execute(sql: str) -> list[dict[str, object]]:
        with engine.connect() as connection:
            if is_postgres:
                connection.exec_driver_sql(f"SET statement_timeout = {_STATEMENT_TIMEOUT_MS}")
            rows = connection.execute(text(sql)).mappings().fetchmany(_EXECUTION_PROBE_ROWS)
            return [dict(row) for row in rows]

    return execute


def _make_minmax_probe(engine: Engine, *, is_postgres: bool) -> MinMaxProbe:
    preparer = engine.dialect.identifier_preparer

    def probe(table_name: str, column_name: str) -> tuple[object, object] | None:
        quoted_table = preparer.quote(table_name)
        quoted_column = preparer.quote(column_name)
        sql = f"SELECT min({quoted_column}) AS lo, max({quoted_column}) AS hi FROM {quoted_table}"
        with engine.connect() as connection:
            if is_postgres:
                connection.exec_driver_sql(f"SET statement_timeout = {_STATEMENT_TIMEOUT_MS}")
            row = connection.execute(text(sql)).one()
        low, high = row.lo, row.hi
        if low is None or high is None:
            return None
        return low, high

    return probe


# --------------------------------------------------------------------------- #
# Reporting and CLI
# --------------------------------------------------------------------------- #


def format_report(report: DatasetLintReport) -> str:
    """Render a human-readable lint report."""

    lines = [
        f"Dataset: {report.dataset_file}",
        f"Mode: {'execution (database checks on)' if report.executed else 'static (no database)'}",
    ]
    for result in report.dataset_results:
        if not result.passed:
            severity = result.severity.value.upper()
            lines.append(f"  [dataset] {severity} {result.rule}: {result.message}")
    for case in report.cases:
        if case.ok and not case.warnings:
            continue
        lines.append(f"  {case.case_id}:")
        for result in case.results:
            if result.passed:
                continue
            lines.append(f"    {result.severity.value.upper()} {result.rule}: {result.message}")
    status = "PASS" if report.ok else "FAIL"
    lines.append(
        f"{status}: {len(report.cases)} case(s), "
        f"{report.error_count} error(s), {report.warning_count} warning(s)"
    )
    return "\n".join(lines)


def _report_to_dict(report: DatasetLintReport) -> dict[str, object]:
    return {
        "dataset_file": report.dataset_file,
        "executed": report.executed,
        "ok": report.ok,
        "error_count": report.error_count,
        "warning_count": report.warning_count,
        "dataset_results": [
            {"rule": r.rule, "passed": r.passed, "severity": r.severity.value, "message": r.message}
            for r in report.dataset_results
        ],
        "cases": [
            {
                "case_id": case.case_id,
                "ok": case.ok,
                "results": [
                    {
                        "rule": r.rule,
                        "passed": r.passed,
                        "severity": r.severity.value,
                        "message": r.message,
                    }
                    for r in case.results
                ],
            }
            for case in report.cases
        ],
    }


def _resolve_dataset_argument(dataset: str) -> str:
    return dataset if dataset.endswith(".json") else f"{dataset}_text2sql.json"


def main(argv: Sequence[str] | None = None) -> int:
    """Lint an evaluation dataset; return a process exit code (0 = pass)."""

    parser = argparse.ArgumentParser(
        description="Lint a text-to-SQL evaluation dataset for provable answerability."
    )
    parser.add_argument(
        "--dataset",
        default=GOLDEN_DATASET_FILE,
        help=(
            "Dataset to lint: a bundled name (e.g. pagila_golden) or a *.json filename "
            f"under {DATASETS_DIR.name}/ (default: {GOLDEN_DATASET_FILE})."
        ),
    )
    parser.add_argument(
        "--database-url",
        default=None,
        help=(
            "SQLAlchemy URL for the target database. When given, execution and "
            "schema-hash checks run; otherwise only the deterministic static checks run."
        ),
    )
    parser.add_argument("--json", action="store_true", help="Emit the report as JSON.")
    args = parser.parse_args(argv)

    dataset_file = _resolve_dataset_argument(args.dataset)
    dataset = load_text2sql_dataset(dataset_file)

    execute: RowExecutor | None = None
    probe_minmax: MinMaxProbe | None = None
    live_schema_hash: str | None = None
    engine: Engine | None = None
    if args.database_url:
        is_postgres = sqlglot_dialect_for(dataset.dialect) == "postgres"
        engine = create_engine(args.database_url, pool_pre_ping=True)
        try:
            execute = _make_executor(engine, is_postgres=is_postgres)
            probe_minmax = _make_minmax_probe(engine, is_postgres=is_postgres)
            live_schema_hash = compute_live_schema_hash(engine)
            report = lint_dataset(
                dataset,
                dataset_file=dataset_file,
                execute=execute,
                probe_minmax=probe_minmax,
                live_schema_hash=live_schema_hash,
            )
        finally:
            engine.dispose()
    else:
        report = lint_dataset(dataset, dataset_file=dataset_file)

    if args.json:
        print(json.dumps(_report_to_dict(report), indent=2))
    else:
        print(format_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
