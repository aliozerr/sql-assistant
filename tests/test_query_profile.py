from __future__ import annotations

from typing import Any

from sql_assistant.evaluation.query_profile import (
    QueryProfile,
    parse_postgres_explain,
    postgres_explain_sql,
    profile_query,
)

# A trimmed but realistic EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) result: a hash
# join over a sequential scan and a sorted index scan, with buffer counts on the
# (cumulative) top node and a sort node holding memory.
EXPLAIN_JSON = [
    {
        "Plan": {
            "Node Type": "Hash Join",
            "Total Cost": 123.45,
            "Actual Rows": 42,
            "Shared Hit Blocks": 100,
            "Shared Read Blocks": 12,
            "Temp Written Blocks": 3,
            "Plans": [
                {"Node Type": "Seq Scan", "Relation Name": "payment", "Actual Rows": 16049},
                {
                    "Node Type": "Sort",
                    "Sort Space Type": "Memory",
                    "Sort Space Used": 2048,
                    "Plans": [
                        {"Node Type": "Hash", "Peak Memory Usage": 512},
                    ],
                },
            ],
        },
        "Planning Time": 0.30,
        "Execution Time": 7.89,
    }
]


def test_postgres_explain_sql_wraps_query() -> None:
    assert postgres_explain_sql("SELECT 1") == "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT 1"


def test_parse_postgres_explain_extracts_core_metrics() -> None:
    profile = parse_postgres_explain(EXPLAIN_JSON)

    assert profile.dialect == "postgresql"
    assert profile.execution_ms == 7.89
    assert profile.planning_ms == 0.30
    assert profile.total_cost == 123.45
    assert profile.actual_rows == 42
    assert profile.shared_blocks_hit == 100
    assert profile.shared_blocks_read == 12
    assert profile.temp_blocks_written == 3
    # Peak in-memory footprint is the largest sort/hash node, walked recursively.
    assert profile.peak_memory_kb == 2048
    assert profile.plan_summary is not None and profile.plan_summary.startswith("Hash Join")


def test_query_profile_byte_proxies() -> None:
    profile = parse_postgres_explain(EXPLAIN_JSON)

    # 12 disk blocks * 8 KiB; (100 + 12) blocks * 8 KiB total footprint.
    assert profile.disk_read_bytes == 12 * 8192
    assert profile.buffer_bytes == 112 * 8192


def test_parse_postgres_explain_degrades_on_unexpected_shape() -> None:
    profile = parse_postgres_explain({"unexpected": True})

    assert profile == QueryProfile(dialect="postgresql", execution_ms=None)
    assert profile.disk_read_bytes is None
    assert profile.buffer_bytes is None


def _executor_returning(payload: object) -> Any:
    def _execute(_conn: Any, _settings: Any, sql: str, **_kwargs: Any) -> list[tuple[object, ...]]:
        assert sql.startswith("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)")
        return [(payload,)]

    return _execute


def test_profile_query_parses_postgres_plan() -> None:
    profile = profile_query(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        sql="SELECT 1",
        dialect="postgres",
        execute=_executor_returning(EXPLAIN_JSON),
    )

    assert profile is not None
    assert profile.execution_ms == 7.89


def test_profile_query_accepts_json_string_payload() -> None:
    import json

    profile = profile_query(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        sql="SELECT 1",
        dialect="postgres",
        execute=_executor_returning(json.dumps(EXPLAIN_JSON)),
    )

    assert profile is not None and profile.total_cost == 123.45


def test_profile_query_skips_non_postgres_dialects() -> None:
    def _unreachable(*_args: Any, **_kwargs: Any) -> list[tuple[object, ...]]:
        raise AssertionError("executor must not run for non-postgres dialects")

    assert (
        profile_query(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            sql="SELECT 1",
            dialect="sqlite",
            execute=_unreachable,
        )
        is None
    )


def test_profile_query_skips_non_readonly_sql() -> None:
    def _unreachable(*_args: Any, **_kwargs: Any) -> list[tuple[object, ...]]:
        raise AssertionError("executor must not run for non-read-only SQL")

    assert (
        profile_query(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            sql="DELETE FROM film",
            dialect="postgres",
            execute=_unreachable,
        )
        is None
    )


def test_profile_query_returns_none_on_executor_failure() -> None:
    def _boom(*_args: Any, **_kwargs: Any) -> list[tuple[object, ...]]:
        raise RuntimeError("connection lost")

    assert (
        profile_query(
            None,  # type: ignore[arg-type]
            None,  # type: ignore[arg-type]
            sql="SELECT 1",
            dialect="postgres",
            execute=_boom,
        )
        is None
    )
