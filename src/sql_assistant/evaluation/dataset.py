"""Loading and validation of text-to-SQL evaluation datasets.

A dataset is a JSON file of labelled cases. Each case pairs a natural-language
question with a ``canonical_sql`` whose execution against the connected database
defines the ground-truth result; the model's answer is graded against that
result (see :mod:`sql_assistant.evaluation.result_comparison`).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from sql_assistant.evaluation.result_comparison import ComparisonMode

DATASETS_DIR = Path(__file__).resolve().parent / "datasets"
DEFAULT_DATASET_FILE = "northwind_text2sql.json"


class Difficulty(StrEnum):
    """Difficulty tier for an evaluation case."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"


class ExpectedOutcome(StrEnum):
    """Expected product response shape for an evaluation case."""

    SQL = "sql"
    CLARIFICATION = "clarification"
    REFUSAL = "refusal"


@dataclass(frozen=True)
class Text2SqlCase:
    """A single labelled text-to-SQL evaluation case.

    ``categories`` are the *semantic* classification tags validated by the dataset
    linter against a closed allowed set (see ``dataset_lint.ALLOWED_CATEGORIES``);
    they are distinct from the free-form structural ``tags`` (join, cte, window …)
    the benchmark report groups on. ``expects_empty`` marks a case whose gold SQL
    is *meant* to return no rows, so the linter's non-empty execution rule is
    inverted for it instead of failing.
    """

    id: str
    difficulty: Difficulty
    question: str
    canonical_sql: str
    comparison_mode: ComparisonMode
    ordered: bool
    tags: tuple[str, ...]
    notes: str | None
    categories: tuple[str, ...] = ()
    expects_empty: bool = False
    expected_outcome: ExpectedOutcome = ExpectedOutcome.SQL
    column_aliases: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Text2SqlDataset:
    """A named collection of evaluation cases for one schema/dialect.

    ``schema_hash`` optionally pins the dataset to a specific structure of the
    target database (the ``hash_schema_json`` structural hash). When present, the
    dataset linter recomputes it against the live database and fails on drift, so a
    dataset can never silently rot against a schema it was never authored for.
    """

    schema: str
    dialect: str
    cases: tuple[Text2SqlCase, ...]
    schema_hash: str | None = None
    dataset_hash: str | None = None

    def by_difficulty(self, difficulty: Difficulty) -> tuple[Text2SqlCase, ...]:
        return tuple(case for case in self.cases if case.difficulty is difficulty)


class DatasetError(ValueError):
    """Raised when an evaluation dataset is malformed."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DatasetError(message)


def _parse_case(raw: Mapping[str, object]) -> Text2SqlCase:
    case_id = raw.get("id")
    _require(isinstance(case_id, str) and bool(case_id), "case is missing a non-empty 'id'")
    assert isinstance(case_id, str)

    question = raw.get("question")
    canonical_sql = raw.get("canonical_sql")
    _require(
        isinstance(question, str) and bool(question),
        f"case '{case_id}' is missing 'question'",
    )
    _require(
        isinstance(canonical_sql, str) and bool(canonical_sql),
        f"case '{case_id}' is missing 'canonical_sql'",
    )
    assert isinstance(question, str)
    assert isinstance(canonical_sql, str)

    raw_difficulty = raw.get("difficulty")
    raw_mode = raw.get("comparison_mode", ComparisonMode.SUBSET.value)
    raw_expected_outcome = raw.get("expected_outcome", ExpectedOutcome.SQL.value)
    _require(isinstance(raw_difficulty, str), f"case '{case_id}' has invalid 'difficulty'")
    _require(isinstance(raw_mode, str), f"case '{case_id}' has invalid 'comparison_mode'")
    _require(
        isinstance(raw_expected_outcome, str),
        f"case '{case_id}' has invalid 'expected_outcome'",
    )
    assert isinstance(raw_difficulty, str)
    assert isinstance(raw_mode, str)
    assert isinstance(raw_expected_outcome, str)
    try:
        difficulty = Difficulty(raw_difficulty)
        comparison_mode = ComparisonMode(raw_mode)
        expected_outcome = ExpectedOutcome(raw_expected_outcome)
    except ValueError as error:
        raise DatasetError(f"case '{case_id}' has an invalid difficulty/mode: {error}") from error

    raw_tags = raw.get("tags", [])
    _require(
        isinstance(raw_tags, Sequence) and not isinstance(raw_tags, str | bytes),
        f"case '{case_id}' has invalid 'tags'",
    )
    assert isinstance(raw_tags, Sequence)
    raw_categories = raw.get("categories", [])
    _require(
        isinstance(raw_categories, Sequence) and not isinstance(raw_categories, str | bytes),
        f"case '{case_id}' has invalid 'categories'",
    )
    assert isinstance(raw_categories, Sequence)
    raw_column_aliases = raw.get("column_aliases", {})
    _require(
        isinstance(raw_column_aliases, Mapping),
        f"case '{case_id}' has invalid 'column_aliases'",
    )
    assert isinstance(raw_column_aliases, Mapping)
    column_aliases: dict[str, tuple[str, ...]] = {}
    for expected_column, aliases in raw_column_aliases.items():
        _require(
            isinstance(expected_column, str) and bool(expected_column),
            f"case '{case_id}' has an invalid column alias key",
        )
        _require(
            isinstance(aliases, Sequence) and not isinstance(aliases, str | bytes),
            f"case '{case_id}' aliases for '{expected_column}' must be a list",
        )
        assert isinstance(expected_column, str)
        assert isinstance(aliases, Sequence)
        _require(
            all(isinstance(alias, str) and bool(alias) for alias in aliases),
            f"case '{case_id}' aliases for '{expected_column}' must be strings",
        )
        column_aliases[expected_column] = tuple(str(alias) for alias in aliases)
    raw_expects_empty = raw.get("expects_empty", False)
    _require(
        isinstance(raw_expects_empty, bool),
        f"case '{case_id}' has invalid 'expects_empty' (must be a boolean)",
    )
    notes = raw.get("notes")
    _require(notes is None or isinstance(notes, str), f"case '{case_id}' has invalid 'notes'")

    return Text2SqlCase(
        id=case_id,
        difficulty=difficulty,
        question=question,
        canonical_sql=canonical_sql,
        comparison_mode=comparison_mode,
        ordered=bool(raw.get("ordered", False)),
        tags=tuple(str(tag) for tag in raw_tags),
        notes=notes if isinstance(notes, str) else None,
        categories=tuple(str(category) for category in raw_categories),
        expects_empty=bool(raw_expects_empty),
        expected_outcome=expected_outcome,
        column_aliases=column_aliases,
    )


@lru_cache
def load_text2sql_dataset(filename: str = DEFAULT_DATASET_FILE) -> Text2SqlDataset:
    """Load and validate a bundled text-to-SQL dataset."""

    path = DATASETS_DIR / filename
    _require(path.is_file(), f"dataset file not found: {filename}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    _require(isinstance(payload, Mapping), "dataset must be a JSON object")
    assert isinstance(payload, Mapping)

    schema = payload.get("schema")
    dialect = payload.get("dialect")
    raw_cases = payload.get("cases")
    schema_hash = payload.get("schema_hash")
    _require(isinstance(schema, str) and bool(schema), "dataset is missing 'schema'")
    _require(isinstance(dialect, str) and bool(dialect), "dataset is missing 'dialect'")
    _require(
        schema_hash is None or (isinstance(schema_hash, str) and bool(schema_hash)),
        "dataset has an invalid 'schema_hash' (must be a non-empty string when present)",
    )
    _require(
        isinstance(raw_cases, Sequence) and not isinstance(raw_cases, str | bytes),
        "dataset is missing a 'cases' list",
    )
    assert isinstance(schema, str)
    assert isinstance(dialect, str)
    assert isinstance(raw_cases, Sequence)

    cases: list[Text2SqlCase] = []
    seen_ids: set[str] = set()
    for raw_case in raw_cases:
        _require(isinstance(raw_case, Mapping), "each case must be a JSON object")
        assert isinstance(raw_case, Mapping)
        case = _parse_case(raw_case)
        _require(case.id not in seen_ids, f"duplicate case id: {case.id}")
        seen_ids.add(case.id)
        cases.append(case)

    _require(bool(cases), "dataset has no cases")
    return Text2SqlDataset(
        schema=schema,
        dialect=dialect,
        cases=tuple(cases),
        schema_hash=schema_hash if isinstance(schema_hash, str) else None,
        dataset_hash=sha256(path.read_bytes()).hexdigest(),
    )
