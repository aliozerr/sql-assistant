from __future__ import annotations

from sql_assistant.evaluation.dataset import Difficulty, Text2SqlCase, Text2SqlDataset
from sql_assistant.evaluation.dataset_lint import (
    ALLOWED_CATEGORIES,
    GOLDEN_DATASET_FILE,
    format_report,
    lint_case_execution,
    lint_case_static,
    lint_dataset,
    sqlglot_dialect_for,
)
from sql_assistant.evaluation.result_comparison import ComparisonMode
from sql_assistant.sql.validator import validate_readonly_sql

DIALECT = "postgres"


def _case(
    sql: str = "SELECT COUNT(*) AS n FROM film",
    *,
    difficulty: Difficulty = Difficulty.EASY,
    categories: tuple[str, ...] = ("aggregation",),
    expects_empty: bool = False,
) -> Text2SqlCase:
    return Text2SqlCase(
        id="case_under_test",
        difficulty=difficulty,
        question="q",
        canonical_sql=sql,
        comparison_mode=ComparisonMode.SUBSET,
        ordered=False,
        tags=(),
        notes=None,
        categories=categories,
        expects_empty=expects_empty,
    )


def _failed_rules(results: list) -> dict[str, str]:
    return {r.rule: r.message for r in results if not r.passed}


# --------------------------------------------------------------------------- #
# static rules
# --------------------------------------------------------------------------- #


def test_static_rules_pass_for_valid_case() -> None:
    results = lint_case_static(_case(), sqlglot_dialect=DIALECT)
    assert not _failed_rules(results)


def test_parse_failure_is_reported() -> None:
    results = lint_case_static(_case("SELEC broken FROM"), sqlglot_dialect=DIALECT)
    failed = _failed_rules(results)
    assert "parse" in failed
    assert "does not parse" in failed["parse"]


def test_non_read_only_sql_is_reported() -> None:
    results = lint_case_static(_case("DELETE FROM film"), sqlglot_dialect=DIALECT)
    assert "read_only" in _failed_rules(results)


def test_difficulty_mismatch_is_reported_with_computed_tier() -> None:
    # A CTE computes 'hard'; declaring it 'easy' must fail with both tiers named.
    sql = "WITH x AS (SELECT film_id FROM film) SELECT COUNT(*) FROM x"
    results = lint_case_static(
        _case(sql, difficulty=Difficulty.EASY, categories=()), sqlglot_dialect=DIALECT
    )
    failed = _failed_rules(results)
    assert "difficulty" in failed
    assert "declared 'easy'" in failed["difficulty"]
    assert "'hard'" in failed["difficulty"]
    assert "CTE" in failed["difficulty"]


def test_difficulty_match_passes() -> None:
    results = lint_case_static(
        _case("SELECT rating, COUNT(*) FROM film GROUP BY rating", difficulty=Difficulty.MEDIUM),
        sqlglot_dialect=DIALECT,
    )
    assert "difficulty" not in _failed_rules(results)


def test_unknown_category_is_reported() -> None:
    results = lint_case_static(
        _case(categories=("aggregation", "vibes")), sqlglot_dialect=DIALECT
    )
    failed = _failed_rules(results)
    assert "categories" in failed
    assert "vibes" in failed["categories"]


def test_expects_empty_requires_empty_result_category() -> None:
    results = lint_case_static(
        _case(expects_empty=True, categories=("aggregation",)), sqlglot_dialect=DIALECT
    )
    assert "empty_result_consistency" in _failed_rules(results)


def test_empty_result_category_requires_expects_empty() -> None:
    results = lint_case_static(
        _case(expects_empty=False, categories=("empty-result",)), sqlglot_dialect=DIALECT
    )
    assert "empty_result_consistency" in _failed_rules(results)


# --------------------------------------------------------------------------- #
# execution rules (injected executor/probe — no real database)
# --------------------------------------------------------------------------- #


def test_execution_with_rows_passes() -> None:
    results = lint_case_execution(
        _case(), sqlglot_dialect=DIALECT, execute=lambda sql: [{"n": 1000}]
    )
    assert not _failed_rules(results)


def test_execution_empty_result_fails_without_expects_empty() -> None:
    results = lint_case_execution(_case(), sqlglot_dialect=DIALECT, execute=lambda sql: [])
    failed = _failed_rules(results)
    assert "execute" in failed
    assert "expects_empty" in failed["execute"]


def test_execution_empty_result_passes_with_expects_empty() -> None:
    case = _case(expects_empty=True, categories=("empty-result",))
    results = lint_case_execution(case, sqlglot_dialect=DIALECT, execute=lambda sql: [])
    assert not _failed_rules(results)


def test_execution_rows_fail_when_expects_empty() -> None:
    case = _case(expects_empty=True, categories=("empty-result",))
    results = lint_case_execution(case, sqlglot_dialect=DIALECT, execute=lambda sql: [{"n": 1}])
    assert "execute" in _failed_rules(results)


def test_execution_error_is_reported() -> None:
    def _boom(sql: str) -> list[dict[str, object]]:
        raise RuntimeError("relation does not exist")

    results = lint_case_execution(_case(), sqlglot_dialect=DIALECT, execute=_boom)
    failed = _failed_rules(results)
    assert "execute" in failed
    assert "relation does not exist" in failed["execute"]


def test_out_of_range_literal_is_warned() -> None:
    case = _case("SELECT title FROM film WHERE release_year = 1997")
    results = lint_case_execution(
        case,
        sqlglot_dialect=DIALECT,
        execute=lambda sql: [{"title": "x"}],
        probe_minmax=lambda table, column: (2006, 2024),
    )
    warnings = [r for r in results if not r.passed and r.severity.value == "warning"]
    assert warnings, "expected a literal_range warning"
    assert "1997" in warnings[0].message
    assert "film.release_year" in warnings[0].message


def test_in_range_literal_produces_no_warning_and_reports_coverage() -> None:
    case = _case("SELECT title FROM film WHERE release_year = 2010")
    results = lint_case_execution(
        case,
        sqlglot_dialect=DIALECT,
        execute=lambda sql: [{"title": "x"}],
        probe_minmax=lambda table, column: (2006, 2024),
    )
    assert not [r for r in results if not r.passed]
    coverage = [r for r in results if r.rule == "literal_range_coverage"]
    assert coverage and "range-checked 1" in coverage[0].message


def test_qualified_column_literal_resolves_through_alias() -> None:
    case = _case(
        "SELECT f.title FROM film f JOIN inventory i ON i.film_id = f.film_id "
        "WHERE f.release_year = 1990",
        difficulty=Difficulty.MEDIUM,
    )
    probed: list[tuple[str, str]] = []

    def _probe(table: str, column: str) -> tuple[object, object]:
        probed.append((table, column))
        return (2006, 2024)

    results = lint_case_execution(
        case, sqlglot_dialect=DIALECT, execute=lambda sql: [{"title": "x"}], probe_minmax=_probe
    )
    assert ("film", "release_year") in probed
    assert any(r.rule == "literal_range" for r in results if not r.passed)


def test_unprobeable_literal_is_skipped_not_failed() -> None:
    case = _case("SELECT title FROM film WHERE rating = 'PG-13'")
    results = lint_case_execution(
        case,
        sqlglot_dialect=DIALECT,
        execute=lambda sql: [{"title": "x"}],
        probe_minmax=lambda table, column: None,
    )
    assert not [r for r in results if not r.passed]


# --------------------------------------------------------------------------- #
# dataset-level rules
# --------------------------------------------------------------------------- #


def _dataset(schema_hash: str | None) -> Text2SqlDataset:
    return Text2SqlDataset(
        schema="pagila",
        dialect="postgresql",
        cases=(_case(),),
        schema_hash=schema_hash,
    )


def test_missing_schema_hash_fails_dataset() -> None:
    report = lint_dataset(_dataset(None), dataset_file="x.json")
    assert not report.ok
    assert any(r.rule == "schema_hash_present" and not r.passed for r in report.dataset_results)


def test_schema_hash_drift_fails_dataset() -> None:
    report = lint_dataset(
        _dataset("a" * 64),
        dataset_file="x.json",
        execute=lambda sql: [{"n": 1}],
        live_schema_hash="b" * 64,
    )
    assert not report.ok
    drift = [r for r in report.dataset_results if r.rule == "schema_hash_match" and not r.passed]
    assert drift and "drift" in drift[0].message


def test_schema_hash_match_passes_dataset() -> None:
    report = lint_dataset(
        _dataset("a" * 64),
        dataset_file="x.json",
        execute=lambda sql: [{"n": 1}],
        live_schema_hash="a" * 64,
    )
    assert report.ok
    assert report.executed


def test_static_report_skips_execution_rules() -> None:
    report = lint_dataset(_dataset("a" * 64), dataset_file="x.json")
    assert not report.executed
    rules = {r.rule for case in report.cases for r in case.results}
    assert "execute" not in rules


def test_warnings_do_not_fail_the_report() -> None:
    dataset = Text2SqlDataset(
        schema="pagila",
        dialect="postgresql",
        cases=(_case("SELECT title FROM film WHERE release_year = 1997"),),
        schema_hash="a" * 64,
    )
    report = lint_dataset(
        dataset,
        dataset_file="x.json",
        execute=lambda sql: [{"title": "x"}],
        probe_minmax=lambda table, column: (2006, 2024),
        live_schema_hash="a" * 64,
    )
    assert report.ok
    assert report.warning_count == 1


def test_format_report_names_failures() -> None:
    report = lint_dataset(_dataset(None), dataset_file="x.json")
    rendered = format_report(report)
    assert "FAIL" in rendered
    assert "schema_hash_present" in rendered


def test_dialect_mapping() -> None:
    assert sqlglot_dialect_for("postgresql") == "postgres"
    assert sqlglot_dialect_for("sqlite") == "sqlite"
    assert sqlglot_dialect_for("mssql") == "tsql"


# --------------------------------------------------------------------------- #
# the bundled golden dataset must pass every deterministic rule
# --------------------------------------------------------------------------- #


def test_golden_dataset_passes_static_lint() -> None:
    from sql_assistant.evaluation.dataset import load_text2sql_dataset

    dataset = load_text2sql_dataset(GOLDEN_DATASET_FILE)
    report = lint_dataset(dataset, dataset_file=GOLDEN_DATASET_FILE)
    failing = [
        (case.case_id, [r.message for r in case.errors]) for case in report.cases if not case.ok
    ]
    assert report.ok, f"golden dataset fails static lint: {failing}"


def test_golden_dataset_is_read_only() -> None:
    from sql_assistant.evaluation.dataset import load_text2sql_dataset

    dataset = load_text2sql_dataset(GOLDEN_DATASET_FILE)
    for case in dataset.cases:
        result = validate_readonly_sql(case.canonical_sql, dialect="postgres")
        assert result.is_valid, f"{case.id}: {result.errors}"


def test_golden_dataset_composition() -> None:
    from sql_assistant.evaluation.dataset import load_text2sql_dataset

    dataset = load_text2sql_dataset(GOLDEN_DATASET_FILE)
    assert len(dataset.cases) == 30
    assert dataset.schema == "pagila"
    assert dataset.schema_hash, "golden dataset must pin a schema_hash"
    for difficulty in Difficulty:
        assert dataset.by_difficulty(difficulty), f"no golden cases for {difficulty}"
    covered = {category for case in dataset.cases for category in case.categories}
    assert covered == set(ALLOWED_CATEGORIES), "every allowed category must be exercised"
