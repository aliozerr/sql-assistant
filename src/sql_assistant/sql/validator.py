from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import sqlglot
from sqlglot import expressions as exp
from sqlglot.errors import ParseError

FORBIDDEN_EXPRESSIONS: tuple[type[Any], ...] = (
    exp.Alter,
    exp.Command,
    exp.Create,
    exp.Delete,
    exp.Drop,
    exp.Insert,
    exp.Into,
    exp.Lock,
    exp.Merge,
    exp.Update,
)

FORBIDDEN_FUNCTION_NAMES = {
    "benchmark",
    "copy",
    "dblink",
    "eval",
    "exec",
    "execute",
    "load_file",
    "pg_advisory_lock",
    "pg_advisory_xact_lock",
    "pg_read_binary_file",
    "pg_read_file",
    "pg_sleep",
    "readfile",
    "sleep",
    "sys_exec",
    "sys_eval",
    "xp_cmdshell",
}


@dataclass(frozen=True)
class SQLValidationResult:
    is_valid: bool
    errors: list[str] = field(default_factory=list)


def validate_readonly_sql(sql: str, *, dialect: str | None = None) -> SQLValidationResult:
    try:
        expressions = sqlglot.parse(sql, read=dialect)
    except ParseError as exc:
        return SQLValidationResult(is_valid=False, errors=[f"SQL parse failed: {exc}"])

    if len(expressions) != 1:
        return SQLValidationResult(
            is_valid=False,
            errors=["Exactly one SQL statement is allowed."],
        )

    expression = expressions[0]
    if not isinstance(expression, exp.Select | exp.Union):
        return SQLValidationResult(
            is_valid=False,
            errors=["Only read-only SELECT-style queries are allowed."],
        )

    forbidden = [node.key for node in expression.walk() if isinstance(node, FORBIDDEN_EXPRESSIONS)]
    if forbidden:
        return SQLValidationResult(
            is_valid=False,
            errors=[f"Forbidden SQL operation(s): {', '.join(sorted(set(forbidden)))}"],
        )

    forbidden_functions = [
        node.name.lower()
        for node in expression.walk()
        if isinstance(node, exp.Func)
        and node.name
        and node.name.lower() in FORBIDDEN_FUNCTION_NAMES
    ]
    if forbidden_functions:
        return SQLValidationResult(
            is_valid=False,
            errors=[
                "Forbidden SQL function(s): "
                f"{', '.join(sorted(set(forbidden_functions)))}",
            ],
        )

    return SQLValidationResult(is_valid=True)
