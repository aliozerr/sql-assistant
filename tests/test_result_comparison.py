from __future__ import annotations

from decimal import Decimal

from sql_assistant.evaluation.result_comparison import (
    ComparisonMode,
    compare_results,
)


def test_identical_results_match() -> None:
    rows = [{"country": "TR", "revenue": 120}, {"country": "US", "revenue": 80}]
    assert compare_results(rows, list(rows)).passed


def test_unordered_match_ignores_row_order() -> None:
    expected = [{"country": "TR", "revenue": 120}, {"country": "US", "revenue": 80}]
    actual = [{"country": "US", "revenue": 80}, {"country": "TR", "revenue": 120}]
    assert compare_results(expected, actual).passed


def test_declared_column_aliases_allow_equivalent_labels_and_reordering() -> None:
    expected = [{"country": "TR", "revenue": 120}]
    # Different column names and a different column order, same values.
    actual = [{"revenue": 120, "nation": "TR"}]
    assert compare_results(
        expected,
        actual,
        column_aliases={"country": ["nation"]},
    ).passed


def test_swapped_semantic_fields_do_not_match_by_value_bag() -> None:
    expected = [{"customer": "Alice", "city": "Paris"}]
    actual = [{"customer": "Paris", "city": "Alice"}]

    assert not compare_results(expected, actual).passed


def test_subset_mode_tolerates_extra_helper_columns() -> None:
    expected = [{"employee_id": 5, "avg_total": 28484.7334}]
    actual = [{"employee_id": 5, "first_name": "Steven", "avg_total": 28484.7334}]
    assert compare_results(expected, actual, mode=ComparisonMode.SUBSET).passed


def test_exact_mode_rejects_extra_columns() -> None:
    expected = [{"employee_id": 5, "avg_total": 28484.7334}]
    actual = [{"employee_id": 5, "first_name": "Steven", "avg_total": 28484.7334}]
    assert not compare_results(expected, actual, mode=ComparisonMode.EXACT).passed


def test_numeric_types_and_rounding_are_normalized() -> None:
    expected = [{"value": 120}]
    actual = [{"value": Decimal("120.00004")}]  # within 4-decimal tolerance of 120
    assert compare_results(expected, actual).passed
    assert compare_results([{"v": 1}], [{"v": 1.0}]).passed


def test_rounding_tolerance_can_reject_real_differences() -> None:
    expected = [{"value": 120.0}]
    actual = [{"value": 120.5}]
    assert not compare_results(expected, actual).passed


def test_numeric_strings_compare_by_value() -> None:
    # The execution layer stringifies driver Decimals (Postgres NUMERIC), so a
    # full-precision gold value and the model's 2-decimal value arrive as strings;
    # they must still compare equal by value, not character-for-character.
    expected = [{"pct": "1.14061331338818249813"}]
    actual = [{"percentage": "1.14"}]
    assert compare_results(
        expected,
        actual,
        column_aliases={"pct": ["percentage"]},
    ).passed
    # A numeric string also equals the same number.
    assert compare_results([{"v": 5}], [{"v": "5"}]).passed


def test_numeric_string_coercion_can_be_disabled() -> None:
    expected = [{"v": "1.14061"}]
    actual = [{"v": "1.14"}]
    assert not compare_results(expected, actual, coerce_numeric_strings=False).passed


def test_non_numeric_strings_stay_strict() -> None:
    assert not compare_results([{"code": "ABC"}], [{"code": "ABD"}]).passed


def test_ordered_tolerates_permutation_within_ties() -> None:
    # Both rank 12 -> the order between the tied rows is arbitrary; same rows.
    expected = [{"cat": "A", "n": 13}, {"cat": "B", "n": 12}, {"cat": "C", "n": 12}]
    actual = [{"cat": "A", "n": 13}, {"cat": "C", "n": 12}, {"cat": "B", "n": 12}]
    assert compare_results(expected, actual, ordered=True).passed


def test_ordered_rejects_genuine_misordering() -> None:
    # 11 placed before 12 -> not a tie, the ranking is actually wrong.
    expected = [{"n": 13}, {"n": 12}, {"n": 11}]
    actual = [{"n": 13}, {"n": 11}, {"n": 12}]
    assert not compare_results(expected, actual, ordered=True).passed


def test_ordered_rejects_different_rows_in_a_tie() -> None:
    # Same rank values but different entities in the tied slot (boundary-tie).
    expected = [{"cat": "A", "n": 12}, {"cat": "B", "n": 12}]
    actual = [{"cat": "A", "n": 12}, {"cat": "X", "n": 12}]
    assert not compare_results(expected, actual, ordered=True).passed


def test_row_count_mismatch_fails() -> None:
    expected = [{"country": "TR", "revenue": 120}]
    actual = [
        {"country": "TR", "revenue": 120},
        {"country": "US", "revenue": 80},
    ]
    result = compare_results(expected, actual)
    assert not result.passed
    assert "row count" in result.reason


def test_subset_cannot_pass_by_returning_extra_rows() -> None:
    # Even though the expected row is present, the extra row must fail it.
    expected = [{"country": "TR", "revenue": 120}]
    actual = [{"country": "TR", "revenue": 120}, {"country": "US", "revenue": 80}]
    assert not compare_results(expected, actual, mode=ComparisonMode.SUBSET).passed


def test_ordered_mode_requires_matching_order() -> None:
    ranked = [{"name": "A", "score": 3}, {"name": "B", "score": 2}, {"name": "C", "score": 1}]
    shuffled = [ranked[1], ranked[0], ranked[2]]
    assert compare_results(ranked, list(ranked), ordered=True).passed
    assert not compare_results(ranked, shuffled, ordered=True).passed
    # The same shuffle still matches when order is not required.
    assert compare_results(ranked, shuffled, ordered=False).passed


def test_string_values_are_trimmed_but_case_sensitive() -> None:
    assert compare_results([{"c": "TR"}], [{"c": " TR "}]).passed
    assert not compare_results([{"c": "TR"}], [{"c": "tr"}]).passed


def test_empty_results_match() -> None:
    assert compare_results([], []).passed


def test_distinct_rows_with_shared_values_match_one_to_one() -> None:
    # Greedy matching must not collapse two distinct rows onto one another.
    expected = [{"a": 1, "b": 1}, {"a": 1, "b": 2}]
    actual = [{"a": 1, "b": 2}, {"a": 1, "b": 1}]
    assert compare_results(expected, actual).passed
    mismatched = [{"a": 1, "b": 1}, {"a": 1, "b": 1}]
    assert not compare_results(expected, mismatched).passed
