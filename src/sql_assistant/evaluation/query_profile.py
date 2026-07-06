"""Per-dialect query efficiency profiling for the text-to-SQL benchmark.

To answer "is the model's SQL as efficient as the ground-truth SQL?" we profile
both queries on the connected database and compare. PostgreSQL gives the richest
signal via ``EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)`` — estimated plan cost,
actual execution time, buffer (I/O) traffic, and peak sort/hash memory. SQLite
and others fall back to wall-clock execution time only (their EXPLAIN exposes no
comparable cost/buffer accounting), which the report notes explicitly.

There is no honest single "RAM used" number for a SQL query; the defensible proxy
on PostgreSQL is buffer traffic (8 KiB blocks touched in cache vs. read from disk)
plus the peak work_mem a sort/hash node held. That is what this module captures.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass

from sql_assistant.core.config import Settings
from sql_assistant.platform.models import DatabaseConnection
from sql_assistant.platform.query.query_execution_service import execute_trusted_readonly_sql
from sql_assistant.sql.validator import validate_readonly_sql

POSTGRES_BLOCK_BYTES = 8192

# Sqlglot dialect string for the only engine with rich EXPLAIN accounting.
_POSTGRES_DIALECT = "postgres"

TrustedExecutor = Callable[..., list[tuple[object, ...]]]


@dataclass(frozen=True)
class QueryProfile:
    """Efficiency signals for a single query execution.

    Fields are ``None`` when the dialect cannot report them, so the report can
    show "—" rather than a misleading zero.
    """

    dialect: str
    execution_ms: float | None
    planning_ms: float | None = None
    total_cost: float | None = None
    actual_rows: int | None = None
    shared_blocks_hit: int | None = None
    shared_blocks_read: int | None = None
    temp_blocks_written: int | None = None
    peak_memory_kb: int | None = None
    plan_summary: str | None = None

    @property
    def disk_read_bytes(self) -> int | None:
        """Bytes read from disk (cache misses) — the I/O-weight proxy."""

        if self.shared_blocks_read is None:
            return None
        return self.shared_blocks_read * POSTGRES_BLOCK_BYTES

    @property
    def buffer_bytes(self) -> int | None:
        """Total buffer footprint (cache hits + disk reads) in bytes."""

        if self.shared_blocks_hit is None and self.shared_blocks_read is None:
            return None
        blocks = (self.shared_blocks_hit or 0) + (self.shared_blocks_read or 0)
        return blocks * POSTGRES_BLOCK_BYTES


def postgres_explain_sql(sql: str) -> str:
    """Wrap a query so PostgreSQL returns a JSON analyze+buffers plan.

    ANALYZE actually runs the query; callers must only pass read-only SQL that
    has already cleared the read-only validator (or the trusted canonical SQL).
    """

    return f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}"


def _as_float(value: object) -> float | None:
    return float(value) if isinstance(value, int | float) else None


def _as_int(value: object) -> int | None:
    return int(value) if isinstance(value, int | float) else None


def _walk_peak_memory_kb(node: dict[str, object]) -> int:
    """Largest in-memory sort/hash footprint (KiB) anywhere in the plan tree."""

    peak = 0
    if node.get("Sort Space Type") == "Memory":
        peak = max(peak, _as_int(node.get("Sort Space Used")) or 0)
    peak = max(peak, _as_int(node.get("Peak Memory Usage")) or 0)
    children = node.get("Plans")
    if isinstance(children, list):
        for child in children:
            if isinstance(child, dict):
                peak = max(peak, _walk_peak_memory_kb(child))
    return peak


def _plan_summary(node: dict[str, object], depth: int = 0, limit: int = 3) -> str:
    """A compact "Node → child → …" string of the top plan node types."""

    label = str(node.get("Node Type", "?"))
    relation = node.get("Relation Name")
    if isinstance(relation, str):
        label = f"{label}({relation})"
    if depth >= limit:
        return label
    children = node.get("Plans")
    if isinstance(children, list) and children and isinstance(children[0], dict):
        return f"{label} → {_plan_summary(children[0], depth + 1, limit)}"
    return label


def parse_postgres_explain(explain_json: object) -> QueryProfile:
    """Build a :class:`QueryProfile` from ``EXPLAIN (… FORMAT JSON)`` output.

    Accepts the parsed JSON (a one-element list wrapping the plan), and is
    defensive about missing keys so a plan shape we did not expect degrades to
    ``None`` fields rather than raising.
    """

    root = explain_json[0] if isinstance(explain_json, list) and explain_json else explain_json
    if not isinstance(root, dict):
        return QueryProfile(dialect="postgresql", execution_ms=None)
    plan = root.get("Plan")
    plan = plan if isinstance(plan, dict) else {}

    peak_memory = _walk_peak_memory_kb(plan) if plan else 0
    return QueryProfile(
        dialect="postgresql",
        execution_ms=_as_float(root.get("Execution Time")),
        planning_ms=_as_float(root.get("Planning Time")),
        total_cost=_as_float(plan.get("Total Cost")),
        actual_rows=_as_int(plan.get("Actual Rows")),
        shared_blocks_hit=_as_int(plan.get("Shared Hit Blocks")),
        shared_blocks_read=_as_int(plan.get("Shared Read Blocks")),
        temp_blocks_written=_as_int(plan.get("Temp Written Blocks")),
        peak_memory_kb=peak_memory or None,
        plan_summary=_plan_summary(plan) if plan else None,
    )


def profile_query(
    connection: DatabaseConnection,
    settings: Settings,
    *,
    sql: str,
    dialect: str,
    timeout_seconds: int = 10,
    execute: TrustedExecutor = execute_trusted_readonly_sql,
) -> QueryProfile | None:
    """Profile a read-only query's efficiency, or ``None`` when unavailable.

    Only PostgreSQL is profiled (via ``EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)``);
    other dialects return ``None`` since the runner already has wall-clock time
    and they expose no comparable cost/buffer accounting. The SQL is re-validated
    read-only before the EXPLAIN actually runs it. Any failure returns ``None`` so
    profiling never aborts a benchmark run. ``execute`` is injectable for tests.
    """

    if dialect != _POSTGRES_DIALECT:
        return None
    if not validate_readonly_sql(sql, dialect=dialect).is_valid:
        return None
    try:
        rows = execute(
            connection, settings, postgres_explain_sql(sql), timeout_seconds=timeout_seconds
        )
    except Exception:  # noqa: BLE001 - profiling is best-effort, never fatal
        return None
    if not rows or not rows[0]:
        return None
    raw = rows[0][0]
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return None
    return parse_postgres_explain(raw)
