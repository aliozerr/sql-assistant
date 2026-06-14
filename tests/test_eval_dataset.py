from __future__ import annotations

import pytest

from sql_assistant.evaluation.dataset import (
    DatasetError,
    Difficulty,
    Text2SqlCase,
    _parse_case,
    load_text2sql_dataset,
)
from sql_assistant.evaluation.result_comparison import ComparisonMode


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
