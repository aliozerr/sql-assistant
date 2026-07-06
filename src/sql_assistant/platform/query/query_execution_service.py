from __future__ import annotations

import hashlib
import threading
from collections import OrderedDict
from dataclasses import dataclass
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from sql_assistant.core.config import Settings
from sql_assistant.platform.metadata.database_connection_test_service import build_sqlalchemy_url
from sql_assistant.platform.models import DatabaseConnection, DatabaseProviderType
from sql_assistant.sql.validator import validate_readonly_sql

# Networked providers reuse a cached, pooled engine so each query avoids a fresh
# TCP+auth handshake. SQLite is excluded: a local file has no handshake cost and
# its connections are not safe to share across the threadpool's worker threads.
_POOLED_PROVIDERS = frozenset({DatabaseProviderType.POSTGRESQL, DatabaseProviderType.MYSQL})
_engine_cache: OrderedDict[tuple[UUID, str], Engine] = OrderedDict()
_engine_cache_lock = threading.Lock()


def _acquire_engine(
    connection: DatabaseConnection, settings: Settings, url: URL | str
) -> tuple[Engine, bool]:
    """Return a usable engine and whether the caller must dispose it.

    Pooled providers get a cached engine keyed by connection id + a hash of the
    resolved URL (so a credential change transparently rebuilds it); SQLite gets
    a throwaway engine the caller disposes.
    """

    if connection.provider_type not in _POOLED_PROVIDERS:
        return create_engine(url, pool_pre_ping=True), True

    # str(URL) masks the password, so render it explicitly for the cache key —
    # a credential change must produce a different key (and a fresh engine).
    url_text = url.render_as_string(hide_password=False) if isinstance(url, URL) else url
    key = (connection.id, hashlib.sha256(url_text.encode("utf-8")).hexdigest())
    with _engine_cache_lock:
        engine = _engine_cache.get(key)
        if engine is None:
            engine = create_engine(
                url,
                pool_pre_ping=True,
                pool_size=settings.user_db_pool_size,
                max_overflow=settings.user_db_max_overflow,
                pool_timeout=settings.user_db_pool_timeout_seconds,
                pool_recycle=settings.user_db_pool_recycle_seconds,
            )
            _engine_cache[key] = engine
        _engine_cache.move_to_end(key)
        while len(_engine_cache) > settings.user_db_engine_cache_size:
            _, evicted = _engine_cache.popitem(last=False)
            evicted.dispose()
        return engine, False


def evict_user_database_engines(connection_id: UUID) -> None:
    """Dispose and drop any cached engines for a connection (on edit/delete)."""

    with _engine_cache_lock:
        stale = [key for key in _engine_cache if key[0] == connection_id]
        for key in stale:
            _engine_cache.pop(key).dispose()


def reset_user_database_engine_cache() -> None:
    """Dispose and clear every cached engine (test isolation / shutdown)."""

    with _engine_cache_lock:
        while _engine_cache:
            _, engine = _engine_cache.popitem()
            engine.dispose()


class ReadOnlyQueryExecutionError(RuntimeError):
    """Raised when a read-only query cannot be executed safely."""


@dataclass(frozen=True)
class ReadOnlyQueryExecutionResult:
    """Bounded result set returned by read-only SQL execution."""

    columns: list[str]
    rows: list[dict[str, object]]
    row_count: int
    duration_ms: int
    row_limit: int
    timeout_seconds: int
    timeout_enforced: bool


def execute_readonly_query(
    connection: DatabaseConnection,
    settings: Settings,
    sql: str,
    *,
    dialect: str,
    row_limit: int = 100,
    timeout_seconds: int = 10,
) -> ReadOnlyQueryExecutionResult:
    """Validate and execute a bounded read-only SQL query."""

    validation = validate_readonly_sql(sql, dialect=dialect)
    if not validation.is_valid:
        raise ReadOnlyQueryExecutionError("SQL validation failed.")
    if row_limit < 1:
        raise ReadOnlyQueryExecutionError("Row limit must be at least 1.")
    if timeout_seconds < 1:
        raise ReadOnlyQueryExecutionError("Timeout must be at least 1 second.")

    engine: Engine | None = None
    should_dispose = False
    started_at = perf_counter()
    try:
        url = build_sqlalchemy_url(connection, settings)
        engine, should_dispose = _acquire_engine(connection, settings, url)
        with engine.connect() as target_connection:
            _configure_readonly_session(
                target_connection,
                connection.provider_type,
                timeout_seconds=timeout_seconds,
            )
            result = target_connection.execute(
                text(_limit_select_sql(sql)),
                {"sql_assistant_row_limit": row_limit},
            )
            rows = [dict(row) for row in result.mappings().all()]
            columns = [str(column) for column in result.keys()]
    except SQLAlchemyError as error:
        raise ReadOnlyQueryExecutionError(
            f"Read-only SQL execution failed: {error.__class__.__name__}"
        ) from error
    except ValueError as error:
        # build_sqlalchemy_url raises ValueError for providers without a driver
        # mapping (e.g. MSSQL). Surface a clean execution error instead of an
        # unhandled 500.
        raise ReadOnlyQueryExecutionError(str(error)) from error
    finally:
        if engine is not None and should_dispose:
            engine.dispose()

    duration_ms = int((perf_counter() - started_at) * 1000)
    return ReadOnlyQueryExecutionResult(
        columns=columns,
        rows=[_json_safe_row(row) for row in rows],
        row_count=len(rows),
        duration_ms=duration_ms,
        row_limit=row_limit,
        timeout_seconds=timeout_seconds,
        timeout_enforced=_is_statement_timeout_enforced(connection.provider_type),
    )


def count_readonly_rows(
    connection: DatabaseConnection,
    settings: Settings,
    *,
    count_sql_by_table: dict[str, str],
    timeout_seconds: int = 10,
) -> dict[str, int]:
    """Run several ``COUNT(*)`` statements over a single read-only engine.

    Reuses one engine/connection for every count instead of building and
    disposing a fresh engine per table. Tables whose count fails (or is not an
    integer) are omitted from the result.
    """

    if not count_sql_by_table:
        return {}

    counts: dict[str, int] = {}
    engine: Engine | None = None
    should_dispose = False
    try:
        url = build_sqlalchemy_url(connection, settings)
        engine, should_dispose = _acquire_engine(connection, settings, url)
        with engine.connect() as target_connection:
            _configure_readonly_session(
                target_connection,
                connection.provider_type,
                timeout_seconds=timeout_seconds,
            )
            for table_name, count_sql in count_sql_by_table.items():
                try:
                    row = target_connection.execute(text(count_sql)).first()
                except SQLAlchemyError:
                    continue
                if row is None:
                    continue
                value = row[0]
                if isinstance(value, int) and not isinstance(value, bool):
                    counts[table_name] = value
    except (SQLAlchemyError, ValueError):
        return counts
    finally:
        if engine is not None and should_dispose:
            engine.dispose()
    return counts


def execute_trusted_readonly_sql(
    connection: DatabaseConnection,
    settings: Settings,
    sql: str,
    *,
    timeout_seconds: int = 10,
) -> list[tuple[object, ...]]:
    """Execute an internally-constructed read-only statement and return raw rows.

    Unlike :func:`execute_readonly_query` this bypasses the SQL validator, so it
    is only for **trusted, internally-built** statements (e.g. an ``EXPLAIN`` of
    already-validated SQL in the evaluation harness) — never raw user SQL. The
    read-only session guard is still applied.
    """

    engine: Engine | None = None
    should_dispose = False
    try:
        url = build_sqlalchemy_url(connection, settings)
        engine, should_dispose = _acquire_engine(connection, settings, url)
        with engine.connect() as target_connection:
            _configure_readonly_session(
                target_connection,
                connection.provider_type,
                timeout_seconds=timeout_seconds,
            )
            result = target_connection.execute(text(sql))
            return [tuple(row) for row in result.fetchall()]
    finally:
        if engine is not None and should_dispose:
            engine.dispose()


def _configure_readonly_session(
    target_connection: Any,
    provider_type: DatabaseProviderType,
    *,
    timeout_seconds: int,
) -> None:
    if provider_type == DatabaseProviderType.SQLITE:
        target_connection.execute(text("PRAGMA query_only = ON"))
        target_connection.execute(text(f"PRAGMA busy_timeout = {timeout_seconds * 1000}"))
        return
    if provider_type == DatabaseProviderType.POSTGRESQL:
        target_connection.execute(text("SET TRANSACTION READ ONLY"))
        timeout_ms = timeout_seconds * 1000
        target_connection.execute(text(f"SET LOCAL statement_timeout = {timeout_ms}"))
        return
    if provider_type == DatabaseProviderType.MYSQL:
        target_connection.execute(text("SET SESSION max_execution_time = :timeout_ms"), {
            "timeout_ms": timeout_seconds * 1000,
        })
        target_connection.execute(text("SET TRANSACTION READ ONLY"))
        return
    # Fail closed: never run a query against a provider whose session we cannot
    # put into a read-only, time-bounded state (e.g. MSSQL is not wired up).
    raise ReadOnlyQueryExecutionError(
        f"Read-only execution is not supported for provider '{provider_type.value}'."
    )


def _is_statement_timeout_enforced(provider_type: DatabaseProviderType) -> bool:
    """Return whether the query timeout is enforced as a statement timeout."""

    return provider_type in {DatabaseProviderType.POSTGRESQL, DatabaseProviderType.MYSQL}


def _limit_select_sql(sql: str) -> str:
    normalized_sql = sql.strip().removesuffix(";")
    # The inner SQL is placed on its own lines so that a trailing single-line
    # comment ("-- ...") in the model-generated SQL cannot comment out the
    # closing paren or the LIMIT clause that caps the result set.
    return (
        "SELECT * FROM (\n"
        f"{normalized_sql}\n"
        ") AS sql_assistant_limited_query LIMIT :sql_assistant_row_limit"
    )


def _json_safe_row(row: dict[str, object]) -> dict[str, object]:
    return {key: _json_safe_value(value) for key, value in row.items()}


def _json_safe_value(value: object) -> object:
    if value is None or isinstance(value, str | int | float | bool):
        return value
    return str(value)
