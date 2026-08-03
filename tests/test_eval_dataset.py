from __future__ import annotations

import pytest

from sql_assistant.evaluation.dataset import (
    DatasetError,
    Difficulty,
    ExpectedOutcome,
    Text2SqlCase,
    _parse_case,
    load_text2sql_dataset,
)
from sql_assistant.evaluation.result_comparison import ComparisonMode
from sql_assistant.sql.validator import validate_readonly_sql


def test_bundled_northwind_dataset_is_well_formed() -> None:
    dataset = load_text2sql_dataset()
    assert dataset.schema == "northwind"
    assert dataset.dialect == "sqlite"

    ids = [case.id for case in dataset.cases]
    assert len(ids) == len(set(ids)), "case ids must be unique"

    for case in dataset.cases:
        assert isinstance(case, Text2SqlCase)
        assert case.question.strip()
        assert case.canonical_sql.strip()
        assert isinstance(case.difficulty, Difficulty)
        assert isinstance(case.comparison_mode, ComparisonMode)


def test_bundled_pagila_dataset_is_well_formed() -> None:
    dataset = load_text2sql_dataset("pagila_text2sql.json")
    assert dataset.schema == "pagila"
    assert dataset.dialect == "postgresql"

    ids = [case.id for case in dataset.cases]
    assert len(ids) == len(set(ids)), "case ids must be unique"

    for case in dataset.cases:
        assert isinstance(case, Text2SqlCase)
        assert case.question.strip()
        assert case.canonical_sql.strip()
        assert isinstance(case.difficulty, Difficulty)
        assert isinstance(case.comparison_mode, ComparisonMode)


def test_pagila_dataset_is_balanced_across_tiers() -> None:
    dataset = load_text2sql_dataset("pagila_text2sql.json")
    counts = {difficulty: len(dataset.by_difficulty(difficulty)) for difficulty in Difficulty}
    assert counts[Difficulty.EASY] == 50
    assert counts[Difficulty.MEDIUM] == 50
    assert counts[Difficulty.HARD] == 50


def test_northwind_dataset_is_balanced_across_tiers() -> None:
    dataset = load_text2sql_dataset()
    counts = {difficulty: len(dataset.by_difficulty(difficulty)) for difficulty in Difficulty}
    assert counts[Difficulty.EASY] == 50
    assert counts[Difficulty.MEDIUM] == 50
    assert counts[Difficulty.HARD] == 50


def test_pagila_canonical_sql_is_read_only_postgres() -> None:
    dataset = load_text2sql_dataset("pagila_text2sql.json")
    for case in dataset.cases:
        result = validate_readonly_sql(case.canonical_sql, dialect="postgres")
        assert result.is_valid, f"{case.id}: {result.errors}"


def test_dataset_covers_every_difficulty_tier() -> None:
    dataset = load_text2sql_dataset()
    for difficulty in Difficulty:
        assert dataset.by_difficulty(difficulty), f"no cases for {difficulty}"


def test_parse_case_rejects_missing_fields() -> None:
    with pytest.raises(DatasetError):
        _parse_case({"difficulty": "easy", "question": "q", "canonical_sql": "SELECT 1"})


def test_parse_case_rejects_invalid_difficulty() -> None:
    with pytest.raises(DatasetError):
        _parse_case(
            {
                "id": "x",
                "difficulty": "trivial",
                "question": "q",
                "canonical_sql": "SELECT 1",
            }
        )


def test_parse_case_defaults_mode_and_order() -> None:
    case = _parse_case(
        {
            "id": "x",
            "difficulty": "easy",
            "question": "q",
            "canonical_sql": "SELECT 1",
        }
    )
    assert case.comparison_mode is ComparisonMode.SUBSET
    assert case.ordered is False
    assert case.tags == ()
    assert case.expected_outcome is ExpectedOutcome.SQL
    assert case.column_aliases == {}


def test_parse_case_reads_expected_outcome() -> None:
    case = _parse_case(
        {
            "id": "clarify",
            "difficulty": "medium",
            "question": "Who is best?",
            "canonical_sql": "SELECT 1",
            "expected_outcome": "clarification",
        }
    )

    assert case.expected_outcome is ExpectedOutcome.CLARIFICATION


def test_parse_case_reads_explicit_column_aliases() -> None:
    case = _parse_case(
        {
            "id": "aliases",
            "difficulty": "easy",
            "question": "Revenue by nation",
            "canonical_sql": "SELECT country, revenue FROM totals",
            "column_aliases": {"country": ["nation"], "revenue": ["total_revenue"]},
        }
    )

    assert case.column_aliases == {
        "country": ("nation",),
        "revenue": ("total_revenue",),
    }


def test_parse_case_defaults_categories_and_expects_empty() -> None:
    case = _parse_case(
        {
            "id": "x",
            "difficulty": "easy",
            "question": "q",
            "canonical_sql": "SELECT 1",
        }
    )
    assert case.categories == ()
    assert case.expects_empty is False


def test_parse_case_reads_categories_and_expects_empty() -> None:
    case = _parse_case(
        {
            "id": "x",
            "difficulty": "easy",
            "question": "q",
            "canonical_sql": "SELECT 1",
            "categories": ["aggregation", "empty-result"],
            "expects_empty": True,
        }
    )
    assert case.categories == ("aggregation", "empty-result")
    assert case.expects_empty is True


def test_parse_case_rejects_non_boolean_expects_empty() -> None:
    with pytest.raises(DatasetError):
        _parse_case(
            {
                "id": "x",
                "difficulty": "easy",
                "question": "q",
                "canonical_sql": "SELECT 1",
                "expects_empty": "yes",
            }
        )


def test_parse_case_rejects_invalid_categories() -> None:
    with pytest.raises(DatasetError):
        _parse_case(
            {
                "id": "x",
                "difficulty": "easy",
                "question": "q",
                "canonical_sql": "SELECT 1",
                "categories": "aggregation",
            }
        )


def test_legacy_datasets_have_no_schema_hash() -> None:
    dataset = load_text2sql_dataset()
    assert dataset.schema_hash is None


def test_golden_dataset_carries_schema_hash() -> None:
    dataset = load_text2sql_dataset("pagila_golden_text2sql.json")
    assert dataset.schema == "pagila"
    assert dataset.dialect == "postgresql"
    assert isinstance(dataset.schema_hash, str)
    assert len(dataset.schema_hash) == 64


def test_golden_dataset_is_well_formed() -> None:
    dataset = load_text2sql_dataset("pagila_golden_text2sql.json")
    ids = [case.id for case in dataset.cases]
    assert len(ids) == len(set(ids)), "case ids must be unique"
    for case in dataset.cases:
        assert case.question.strip()
        assert case.canonical_sql.strip()
        assert isinstance(case.difficulty, Difficulty)
        if case.expects_empty:
            assert "empty-result" in case.categories
