"""Objective, SQL-derived difficulty classification for evaluation cases.

The difficulty of a text-to-SQL case is not a matter of taste — it is a property
of the gold SQL. This module derives it deterministically from the ``canonical_sql``
via sqlglot so the label can be *enforced* (declared tier == computed tier) instead
of hand-waved. The boundaries are:

* ``easy``   — a single table, no join, and none of the medium/hard signals.
* ``medium`` — one or two joins, and/or ``GROUP BY`` / ``HAVING`` / a top-N
  (``LIMIT``/``FETCH``) / a date function.
* ``hard``   — three or more joins, or a subquery / CTE / window function /
  set operation (``UNION``/``EXCEPT``/``INTERSECT``).

Hard signals win over medium ones, and medium over easy, so exactly one tier is
returned. Comma-style joins (``FROM a, b``) are normalised to join nodes by
sqlglot and therefore counted like explicit joins.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import sqlglot
from sqlglot import expressions as exp
from sqlglot.errors import ParseError

from sql_assistant.evaluation.dataset import Difficulty

# Function expression types that signal date/time reasoning. Guarded by name at
# build time so a sqlglot version that renames or drops one degrades gracefully
# rather than raising at import.
_DATE_FUNCTION_TYPE_NAMES = (
    "Extract",
    "DatePart",
    "DateTrunc",
    "TimestampTrunc",
    "CurrentDate",
    "CurrentTime",
    "CurrentTimestamp",
    "Date",
    "DateAdd",
    "DateSub",
    "DateDiff",
    "DateFromParts",
    "TsOrDsToDate",
    "TsOrDsAdd",
    "StrToDate",
    "StrToTime",
    "TimeToStr",
    "MonthsBetween",
    "Interval",
)
def _resolve_date_function_types() -> tuple[type[exp.Expression], ...]:
    resolved: list[type[exp.Expression]] = []
    for name in _DATE_FUNCTION_TYPE_NAMES:
        candidate = getattr(exp, name, None)
        if isinstance(candidate, type) and issubclass(candidate, exp.Expression):
            resolved.append(candidate)
    return tuple(resolved)


_DATE_FUNCTION_TYPES = _resolve_date_function_types()

# Bare function names (parsed as anonymous functions) that also signal date logic.
_DATE_FUNCTION_ANON_NAMES = frozenset(
    {
        "age",
        "date_trunc",
        "date_part",
        "datediff",
        "date_add",
        "date_sub",
        "to_char",
        "to_date",
        "make_date",
        "months_between",
        "now",
        "current_date",
        "extract",
    }
)


class DifficultyError(ValueError):
    """Raised when SQL cannot be parsed for difficulty classification."""


@dataclass(frozen=True)
class DifficultySignals:
    """The structural signals a difficulty tier is derived from."""

    join_count: int
    has_group_by: bool
    has_having: bool
    has_top_n: bool
    has_date_function: bool
    has_subquery: bool
    has_cte: bool
    has_window: bool
    has_set_operation: bool

    @property
    def hard_reasons(self) -> tuple[str, ...]:
        reasons: list[str] = []
        if self.join_count >= 3:
            reasons.append(f"{self.join_count} joins")
        if self.has_subquery:
            reasons.append("subquery")
        if self.has_cte:
            reasons.append("CTE")
        if self.has_window:
            reasons.append("window function")
        if self.has_set_operation:
            reasons.append("set operation")
        return tuple(reasons)

    @property
    def medium_reasons(self) -> tuple[str, ...]:
        reasons: list[str] = []
        if self.join_count in (1, 2):
            reasons.append(f"{self.join_count} join(s)")
        if self.has_group_by:
            reasons.append("GROUP BY")
        if self.has_having:
            reasons.append("HAVING")
        if self.has_top_n:
            reasons.append("top-N")
        if self.has_date_function:
            reasons.append("date function")
        return tuple(reasons)

    @property
    def tier(self) -> Difficulty:
        if self.hard_reasons:
            return Difficulty.HARD
        if self.medium_reasons:
            return Difficulty.MEDIUM
        return Difficulty.EASY

    @property
    def reason(self) -> str:
        if self.tier is Difficulty.HARD:
            return "hard: " + ", ".join(self.hard_reasons)
        if self.tier is Difficulty.MEDIUM:
            return "medium: " + ", ".join(self.medium_reasons)
        return "easy: single table, no join or aggregation signals"


def _uses_date_function(expression: exp.Expression) -> bool:
    if _DATE_FUNCTION_TYPES and any(
        isinstance(node, _DATE_FUNCTION_TYPES) for node in expression.walk()
    ):
        return True
    return any(
        node.name.casefold() in _DATE_FUNCTION_ANON_NAMES
        for node in expression.find_all(exp.Anonymous)
    )


def _has_subquery(expression: exp.Expression) -> bool:
    """Whether the statement nests a subquery/derived table under another SELECT.

    Robust to every shape a subquery takes — ``IN (SELECT …)``, ``EXISTS (SELECT …)``
    (which does *not* wrap the inner SELECT in ``exp.Subquery``), a scalar subquery
    in the projection, and a ``FROM (SELECT …)`` derived table. A ``SELECT`` counts
    only when it has a ``SELECT`` ancestor and is not the direct body of a CTE (CTE
    bodies and top-level ``UNION`` branches are covered by their own signals).
    """

    for select in expression.find_all(exp.Select):
        if isinstance(select.parent, exp.CTE):
            continue
        ancestor = select.parent
        while ancestor is not None:
            if isinstance(ancestor, exp.Select):
                return True
            ancestor = ancestor.parent
    return False


def analyze_sql(sql: str, *, dialect: str) -> DifficultySignals:
    """Parse gold SQL and extract the structural difficulty signals.

    ``dialect`` is a sqlglot dialect name (e.g. ``postgres``, ``sqlite``). Raises
    :class:`DifficultyError` when the SQL cannot be parsed.
    """

    try:
        expression = cast(exp.Expression, sqlglot.parse_one(sql, read=dialect))
    except ParseError as error:
        raise DifficultyError(f"could not parse SQL for classification: {error}") from error

    return DifficultySignals(
        join_count=sum(1 for _ in expression.find_all(exp.Join)),
        has_group_by=any(True for _ in expression.find_all(exp.Group)),
        has_having=any(True for _ in expression.find_all(exp.Having)),
        has_top_n=any(True for _ in expression.find_all(exp.Limit))
        or any(True for _ in expression.find_all(exp.Fetch)),
        has_date_function=_uses_date_function(expression),
        has_subquery=_has_subquery(expression),
        has_cte=any(True for _ in expression.find_all(exp.CTE)),
        has_window=any(True for _ in expression.find_all(exp.Window)),
        has_set_operation=any(True for _ in expression.find_all(exp.SetOperation)),
    )


def classify_difficulty(sql: str, *, dialect: str) -> Difficulty:
    """Return the objective difficulty tier derived from gold SQL."""

    return analyze_sql(sql, dialect=dialect).tier
