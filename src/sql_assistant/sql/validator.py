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
    "get_lock",
    "load_file",
    "lo_export",
    "lo_import",
    "nextval",
    "pg_advisory_lock",
    "pg_advisory_lock_shared",
    "pg_advisory_xact_lock",
    "pg_advisory_unlock",
    "pg_advisory_unlock_all",
    "pg_advisory_unlock_shared",
    "pg_advisory_xact_lock_shared",
    "pg_backup_start",
    "pg_backup_stop",
    "pg_cancel_backend",
    "pg_create_physical_replication_slot",
    "pg_create_restore_point",
    "pg_create_subscription",
    "pg_create_logical_replication_slot",
    "pg_drop_replication_slot",
    "pg_log_backend_memory_contexts",
    "pg_logical_emit_message",
    "pg_ls_dir",
    "pg_notify",
    "pg_read_binary_file",
    "pg_read_file",
    "pg_reload_conf",
    "pg_rotate_logfile",
    "pg_sleep_for",
    "pg_sleep_until",
    "pg_start_backup",
    "pg_stat_reset",
    "pg_stat_reset_replication_slot",
    "pg_stat_reset_shared",
    "pg_stat_reset_single_function_counters",
    "pg_stat_reset_single_table_counters",
    "pg_stop_backup",
    "pg_sleep",
    "pg_switch_wal",
    "pg_switch_xlog",
    "pg_terminate_backend",
    "pg_wal_replay_pause",
    "pg_wal_replay_resume",
    "pg_xlog_replay_pause",
    "pg_xlog_replay_resume",
    "readfile",
    "release_lock",
    "set_config",
    "setval",
    "sleep",
    "sys_exec",
    "sys_eval",
    "xp_cmdshell",
    # Arbitrary-statement execution: these take a SQL/query string and run it,
    # which would smuggle writes/DDL past the AST-level checks.
    "query_to_xml",
    "query_to_xmlschema",
    "query_to_xml_and_xmlschema",
    "cursor_to_xml",
    "cursor_to_xmlschema",
    "dblink_exec",
    # dblink connection primitives: outbound connections to arbitrary hosts
    # (SSRF / credential probing) even before a query is run.
    "dblink_connect",
    "dblink_connect_u",
    "dblink_disconnect",
    # Large object read/write (file exfiltration and write primitives).
    "lo_get",
    "lo_put",
    "lo_from_bytea",
    "lo_unlink",
    "loread",
    "lowrite",
    # Server-side file access and directory listing.
    "pg_file_write",
    "pg_file_rename",
    "pg_file_unlink",
    "pg_file_sync",
    "pg_ls_logdir",
    "pg_ls_waldir",
    "pg_ls_tmpdir",
    "pg_ls_archive_statusdir",
    # Sequence / transaction state with side effects.
    "currval",
    "lastval",
    "txid_current",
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
