from __future__ import annotations

import pytest

from sql_assistant.evaluation.dataset import Difficulty
from sql_assistant.evaluation.difficulty import (
    DifficultyError,
    analyze_sql,
    classify_difficulty,
)

DIALECT = "postgres"


def _tier(sql: str) -> Difficulty:
    return classify_difficulty(sql, dialect=DIALECT)


# --------------------------------------------------------------------------- #
# easy: single table, no join, none of the medium/hard signals
# --------------------------------------------------------------------------- #


def test_single_table_count_is_easy() -> None:
    assert _tier("SELECT COUNT(*) FROM film") is Difficulty.EASY


def test_single_table_filter_is_easy() -> None:
    assert _tier("SELECT title FROM film WHERE rating = 'G'") is Difficulty.EASY


def test_single_table_order_by_without_limit_is_easy() -> None:
    assert _tier("SELECT title FROM film ORDER BY title") is Difficulty.EASY


# --------------------------------------------------------------------------- #
# medium: 1-2 joins and/or GROUP BY / HAVING / top-N / date functions
# --------------------------------------------------------------------------- #


def test_one_join_is_medium() -> None:
    sql = "SELECT f.title FROM film f JOIN inventory i ON i.film_id = f.film_id"
    assert _tier(sql) is Difficulty.MEDIUM


def test_two_joins_is_medium() -> None:
    sql = (
        "SELECT c.first_name FROM customer c "
        "JOIN rental r ON r.customer_id = c.customer_id "
        "JOIN inventory i ON i.inventory_id = r.inventory_id"
    )
    assert _tier(sql) is Difficulty.MEDIUM


def test_comma_join_counts_as_join() -> None:
    sql = "SELECT * FROM film f, inventory i WHERE i.film_id = f.film_id"
    assert _tier(sql) is Difficulty.MEDIUM


def test_group_by_is_medium() -> None:
    assert _tier("SELECT rating, COUNT(*) FROM film GROUP BY rating") is Difficulty.MEDIUM


def test_having_is_medium() -> None:
    sql = "SELECT rating, COUNT(*) FROM film GROUP BY rating HAVING COUNT(*) > 10"
    assert _tier(sql) is Difficulty.MEDIUM


def test_top_n_limit_is_medium() -> None:
    sql = "SELECT title FROM film ORDER BY length DESC LIMIT 5"
    assert _tier(sql) is Difficulty.MEDIUM


def test_extract_date_function_is_medium() -> None:
    sql = "SELECT EXTRACT(MONTH FROM rental_date) FROM rental"
    assert _tier(sql) is Difficulty.MEDIUM


def test_date_trunc_is_medium() -> None:
    sql = "SELECT DATE_TRUNC('month', payment_date) FROM payment"
    assert _tier(sql) is Difficulty.MEDIUM


# --------------------------------------------------------------------------- #
# hard: >= 3 joins, or subquery / CTE / window / set operation
# --------------------------------------------------------------------------- #


def test_three_joins_is_hard() -> None:
    sql = (
        "SELECT a.first_name FROM actor a "
        "JOIN film_actor fa ON fa.actor_id = a.actor_id "
        "JOIN film_category fc ON fc.film_id = fa.film_id "
        "JOIN category c ON c.category_id = fc.category_id"
    )
    assert _tier(sql) is Difficulty.HARD


def test_scalar_subquery_is_hard() -> None:
    sql = "SELECT title FROM film WHERE length > (SELECT AVG(length) FROM film)"
    assert _tier(sql) is Difficulty.HARD


def test_in_subquery_is_hard() -> None:
    sql = "SELECT title FROM film WHERE film_id IN (SELECT film_id FROM inventory)"
    assert _tier(sql) is Difficulty.HARD


def test_not_exists_subquery_is_hard() -> None:
    sql = (
        "SELECT f.title FROM film f WHERE NOT EXISTS "
        "(SELECT 1 FROM inventory i WHERE i.film_id = f.film_id)"
    )
    assert _tier(sql) is Difficulty.HARD


def test_derived_table_is_hard() -> None:
    sql = "SELECT z.c FROM (SELECT COUNT(*) AS c FROM film) z"
    assert _tier(sql) is Difficulty.HARD


def test_cte_is_hard() -> None:
    sql = "WITH x AS (SELECT film_id FROM film) SELECT COUNT(*) FROM x"
    assert _tier(sql) is Difficulty.HARD


def test_window_function_is_hard() -> None:
    sql = "SELECT title, ROW_NUMBER() OVER (ORDER BY length DESC) FROM film"
    assert _tier(sql) is Difficulty.HARD


def test_union_is_hard() -> None:
    sql = "SELECT film_id FROM film UNION SELECT film_id FROM inventory"
    assert _tier(sql) is Difficulty.HARD


def test_except_is_hard() -> None:
    sql = "SELECT film_id FROM film EXCEPT SELECT film_id FROM inventory"
    assert _tier(sql) is Difficulty.HARD


def test_hard_signal_wins_over_medium_signals() -> None:
    # GROUP BY + LIMIT are medium, but the CTE forces hard.
    sql = (
        "WITH spend AS (SELECT customer_id, SUM(amount) AS total FROM payment "
        "GROUP BY customer_id) SELECT * FROM spend ORDER BY total DESC LIMIT 5"
    )
    assert _tier(sql) is Difficulty.HARD


# --------------------------------------------------------------------------- #
# signals and errors
# --------------------------------------------------------------------------- #


def test_signals_report_reasons() -> None:
    signals = analyze_sql(
        "SELECT rating, COUNT(*) FROM film GROUP BY rating HAVING COUNT(*) > 10",
        dialect=DIALECT,
    )
    assert signals.tier is Difficulty.MEDIUM
    assert "GROUP BY" in signals.reason
    assert "HAVING" in signals.reason


def test_unparseable_sql_raises() -> None:
    with pytest.raises(DifficultyError):
        classify_difficulty("SELEC broken FROM", dialect=DIALECT)
