from __future__ import annotations

import pytest
import sqlglot

from sql_assistant.platform.models import DatabaseProviderType
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    _configure_readonly_session,
    _limit_select_sql,
)


def _executable(wrapped_sql: str) -> str:
    return wrapped_sql.replace(":sql_assistant_row_limit", "100")


def test_limit_wrapper_survives_trailing_line_comment() -> None:
    wrapped = _limit_select_sql("SELECT id FROM users -- newest first")

    # The trailing line comment must not swallow the closing paren or LIMIT, so
    # the wrapped statement still parses and still carries an outer LIMIT.
    parsed = sqlglot.parse_one(_executable(wrapped), read="postgres")
    assert parsed.args.get("limit") is not None


def test_limit_wrapper_caps_multiline_query_ending_in_comment() -> None:
    inner = "SELECT id\nFROM users\n-- only active\n"
    wrapped = _limit_select_sql(inner)

    parsed = sqlglot.parse_one(_executable(wrapped), read="postgres")
    assert parsed.args.get("limit") is not None


def test_limit_wrapper_strips_trailing_semicolon() -> None:
    wrapped = _limit_select_sql("SELECT 1;")

    subquery = wrapped.split("AS sql_assistant_limited_query")[0]
    assert ";" not in subquery


class _RecordingConnection:
    def __init__(self) -> None:
        self.executed = False

    def execute(self, *args: object, **kwargs: object) -> None:
        self.executed = True


def test_configure_readonly_session_fails_closed_for_unsupported_provider() -> None:
    connection = _RecordingConnection()

    # MSSQL has no read-only/timeout wiring; it must be rejected before any
    # statement runs rather than silently executing in a writable session.
    with pytest.raises(ReadOnlyQueryExecutionError):
        _configure_readonly_session(
            connection,
            DatabaseProviderType.MSSQL,
            timeout_seconds=10,
        )
    assert connection.executed is False
