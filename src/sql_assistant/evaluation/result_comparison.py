"""Result-set equivalence for text-to-SQL evaluation.

Answers are scored by whether the *executed result* matches the ground-truth
result (execution accuracy), not by SQL-string equality — different SQL can be
equally correct. The comparison is deliberately column-name and column-order
agnostic: a model may alias or reorder columns, and (in ``subset`` mode) add
extra helper columns, without being marked wrong, as long as the answer values
are present.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum

# Rows arrive as the bounded execution metadata shape: a list of column->value
# mappings. We only ever look at the values, never the column names.
ResultRow = dict[str, object]
NormalizedValue = tuple[int, object]
RowValues = Counter[NormalizedValue]

DEFAULT_DECIMAL_PLACES = 2


class ComparisonMode(StrEnum):
    """How strictly a model row must line up with a ground-truth row.

    ``EXACT``  — the row's value multiset must match exactly (no extra columns).
    ``SUBSET`` — every ground-truth value must appear in the model row, so extra
                 helper columns are tolerated. This is the forgiving default.
    """

    EXACT = "exact"
    SUBSET = "subset"


@dataclass(frozen=True)
class ResultComparison:
    """Outcome of comparing a model result against a ground-truth result."""

    passed: bool
    mode: ComparisonMode
    ordered: bool
    expected_row_count: int
    actual_row_count: int
    reason: str


def _quantize(value: object, decimal_places: int) -> Decimal | None:
    try:
        return Decimal(str(value)).quantize(
            Decimal(1).scaleb(-decimal_places), rounding=ROUND_HALF_UP
        )
    except (InvalidOperation, ValueError):
        return None


def _normalize_value(
    value: object, decimal_places: int, *, coerce_numeric_strings: bool = False
) -> NormalizedValue:
    """Return a hashable, type-tagged, tolerance-rounded representation of a cell.

    The leading tag keeps types from colliding (the string ``"1"`` must not equal
    the number ``1``), while all numerics share a tag so ``1``, ``1.0`` and
    ``Decimal("1.0000")`` compare equal. With ``coerce_numeric_strings`` a string
    that parses as a number is treated as numeric — needed because the execution
    layer stringifies driver ``Decimal`` values (Postgres ``NUMERIC``), which would
    otherwise be compared character-for-character and defeat the rounding tolerance.
    """

    if value is None:
        return (0, None)
    if isinstance(value, bool):
        return (1, value)
    if isinstance(value, (int, float, Decimal)):
        quantized = _quantize(value, decimal_places)
        return (2, quantized) if quantized is not None else (4, str(value))
    if isinstance(value, str):
        if coerce_numeric_strings:
            quantized = _quantize(value.strip(), decimal_places)
            if quantized is not None:
                return (2, quantized)
        return (3, value.strip())
    return (4, str(value))


def _row_values(
    row: ResultRow, decimal_places: int, *, coerce_numeric_strings: bool = False
) -> RowValues:
    return Counter(
        _normalize_value(value, decimal_places, coerce_numeric_strings=coerce_numeric_strings)
        for value in row.values()
    )


def _row_matches(expected: RowValues, actual: RowValues, mode: ComparisonMode) -> bool:
    if mode is ComparisonMode.EXACT:
        return expected == actual
    return all(actual[value] >= count for value, count in expected.items())


def _has_perfect_matching(
    expected_rows: list[RowValues],
    actual_rows: list[RowValues],
    mode: ComparisonMode,
) -> bool:
    """Return whether every expected row can be matched to a distinct actual row.

    Kuhn's bipartite-matching algorithm; result sets in evaluation cases are
    small, so the simple augmenting-path search is more than fast enough.
    """

    match_for_actual: dict[int, int] = {}

    def _try_assign(expected_index: int, visited: set[int]) -> bool:
        for actual_index, actual in enumerate(actual_rows):
            if actual_index in visited:
                continue
            if not _row_matches(expected_rows[expected_index], actual, mode):
                continue
            visited.add(actual_index)
            owner = match_for_actual.get(actual_index)
            if owner is None or _try_assign(owner, visited):
                match_for_actual[actual_index] = expected_index
                return True
        return False

    for expected_index in range(len(expected_rows)):
        if not _try_assign(expected_index, set()):
            return False
    return True


def compare_results(
    expected: list[ResultRow],
    actual: list[ResultRow],
    *,
    mode: ComparisonMode = ComparisonMode.SUBSET,
    ordered: bool = False,
    decimal_places: int = DEFAULT_DECIMAL_PLACES,
    coerce_numeric_strings: bool = True,
) -> ResultComparison:
    """Compare a model result against the ground-truth result.

    With ``ordered`` set, rows are compared position-by-position (for questions
    that imply a ranking); otherwise rows are matched as an unordered bag. A
    differing row count always fails — the model cannot pass by returning extra
    or missing rows. ``coerce_numeric_strings`` (on by default) compares
    numeric-looking strings by value, since the execution layer stringifies driver
    ``Decimal``/``NUMERIC`` values.
    """

    expected_values = [
        _row_values(row, decimal_places, coerce_numeric_strings=coerce_numeric_strings)
        for row in expected
    ]
    actual_values = [
        _row_values(row, decimal_places, coerce_numeric_strings=coerce_numeric_strings)
        for row in actual
    ]

    def _result(passed: bool, reason: str) -> ResultComparison:
        return ResultComparison(
            passed=passed,
            mode=mode,
            ordered=ordered,
            expected_row_count=len(expected),
            actual_row_count=len(actual),
            reason=reason,
        )

    if len(expected_values) != len(actual_values):
        return _result(
            False,
            f"row count mismatch: expected {len(expected_values)}, got {len(actual_values)}",
        )

    if ordered:
        for index, (expected_row, actual_row) in enumerate(
            zip(expected_values, actual_values, strict=True)
        ):
            if not _row_matches(expected_row, actual_row, mode):
                return _result(False, f"row {index} differs from the expected result")
        return _result(True, "all rows match in order")

    if not _has_perfect_matching(expected_values, actual_values, mode):
        return _result(False, "results contain rows that do not match the expected result")
    return _result(True, "all rows match")
