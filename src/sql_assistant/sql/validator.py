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
    # Remaining PostgreSQL server-file readers and directory listers. These read
    # the API host's filesystem with the database role's privileges, so they are
    # denied even though the statement itself is a plain SELECT.
    "pg_stat_file",
    "pg_ls_logicalsnapdir",
    "pg_ls_logicalmapdir",
    "pg_ls_replslotdir",
    "pg_current_logfile",
    # Large-object primitives not covered above (open/read/write/seek a LO by
    # descriptor is a file read/write primitive in pieces).
    "lo_create",
    "lo_open",
    "lo_close",
    "lo_read",
    "lo_write",
    "lo_lseek",
    "lo_lseek64",
    "lo_tell",
    "lo_tell64",
    "lo_truncate",
    "lo_truncate64",
    # Remaining dblink cursor/query primitives: each one moves data over an
    # outbound connection to an arbitrary host.
    "dblink_open",
    "dblink_fetch",
    "dblink_close",
    "dblink_send_query",
    "dblink_get_result",
    "dblink_cancel_query",
    "dblink_error_message",
    "dblink_get_connections",
    "dblink_get_pkey",
    "dblink_get_notify",
    "dblink_build_sql_insert",
    "dblink_build_sql_update",
    "dblink_build_sql_delete",
    # Replication / snapshot / server control.
    "pg_promote",
    "pg_export_snapshot",
    "pg_import_system_collations",
    "pg_replication_origin_create",
    "pg_replication_origin_drop",
    "pg_replication_origin_session_setup",
    "pg_replication_origin_session_reset",
    "pg_replication_origin_xact_setup",
    "pg_replication_origin_xact_reset",
    "pg_replication_slot_advance",
    "pg_copy_physical_replication_slot",
    "pg_copy_logical_replication_slot",
    # MySQL lock/replication waits with side effects or unbounded blocking.
    "is_free_lock",
    "is_used_lock",
    "master_pos_wait",
    "source_pos_wait",
    "release_all_locks",
    # SQL Server command execution, registry, and file/remote data access.
    "xp_dirtree",
    "xp_fileexist",
    "xp_subdirs",
    "xp_regread",
    "xp_regwrite",
    "xp_regdeletekey",
    "xp_regdeletevalue",
    "xp_regenumvalues",
    "sp_oacreate",
    "sp_oamethod",
    "sp_execute_external_script",
    "openrowset",
    "opendatasource",
    "openquery",
    # SQLite file/extension primitives (shipped by the CLI and common builds).
    "writefile",
    "load_extension",
    "edit",
    "fts3_tokenizer",
}

# Functions allowed in a statement that reads from no table at all. sqlglot
# parses the standard SQL surface into typed nodes, so a call that arrives as an
# anonymous function is one its grammar does not recognize — which is exactly
# where privileged server routines live (``pg_stat_file``, a workspace's own
# SECURITY DEFINER routine). Those must be named here to be allowed; recognized
# builtins (CAST, COALESCE, SUM, ROW_NUMBER, CURRENT_DATE, …) are allowed as a
# family, and the deny list above still applies to every function either way.
SAFE_SOURCELESS_FUNCTION_NAMES = frozenset(
    {
        # Date/time helpers that dialects spell differently enough that sqlglot
        # leaves some of them anonymous.
        "age",
        "date_add",
        "date_diff",
        "date_part",
        "date_sub",
        "date_trunc",
        "datetime",
        "julianday",
        "make_date",
        "make_time",
        "make_timestamp",
        "strftime",
        "timezone",
        "to_char",
        "to_date",
        "to_timestamp",
        "unixepoch",
        # Row-generating helpers used for calendars and gap filling.
        "generate_series",
        "unnest",
        # String scalars.
        "ascii",
        "btrim",
        "chr",
        "format",
        "initcap",
        "left",
        "lpad",
        "ltrim",
        "regexp_replace",
        "regexp_substr",
        "reverse",
        "right",
        "rpad",
        "rtrim",
        "split_part",
        "translate",
        # Numeric scalars.
        "cbrt",
        "degrees",
        "div",
        "gcd",
        "lcm",
        "mod",
        "pi",
        "radians",
        "sign",
        "trunc",
        "width_bucket",
        # Null/typing helpers.
        "num_nonnulls",
        "num_nulls",
        "typeof",
    }
)

# sqlglot node types that mean "this function name is not part of the recognized
# grammar". Guarded by ``getattr`` so a sqlglot upgrade that renames or drops one
# of them degrades to fewer anonymous classes rather than an import error.
_ANONYMOUS_FUNCTION_TYPES: tuple[type[Any], ...] = tuple(
    node_type
    for node_type in (
        getattr(exp, "Anonymous", None),
        getattr(exp, "AnonymousAggFunc", None),
        getattr(exp, "ParameterizedAgg", None),
    )
    if isinstance(node_type, type)
)


def _function_identity(node: exp.Func) -> str:
    """Return the lowercase call name of a function node.

    ``Expression.name`` is the *first argument's* text for recognized functions
    (``CAST(sleep AS INT)`` reports ``sleep``), so it can only be trusted for
    anonymous calls. Recognized nodes report their canonical SQL name instead,
    which keeps the deny list matching real calls and not column names.
    """

    if isinstance(node, _ANONYMOUS_FUNCTION_TYPES):
        return (node.name or "").lower()
    return node.sql_name().lower()


def _reads_from_a_table(expression: exp.Expression) -> bool:
    """Return whether the statement reads from at least one named table.

    A table-valued call (``FROM dblink(...)``) parses as a ``Table`` whose inner
    node is the function and whose name is empty, so it is not a table read.
    """

    return any(
        bool(table.name) and not isinstance(table.this, exp.Func)
        for table in expression.find_all(exp.Table)
    )


def unsafe_sourceless_functions(expression: exp.Expression) -> list[str]:
    """Return the functions that make a table-less statement unsafe.

    A statement whose only data sources are function calls never reaches the
    schema-alignment analysis (there are no tables to check), so nothing but the
    target role's privileges stands between the caller and whatever the function
    exposes. Such a statement is therefore allowed only when every function in
    it is known-safe. Statements that do read a table are unaffected; the deny
    list is what covers a privileged call sitting next to a real table read.
    """

    if _reads_from_a_table(expression):
        return []
    unsafe_names = {
        _function_identity(node) or "<anonymous>"
        for node in expression.walk()
        if isinstance(node, _ANONYMOUS_FUNCTION_TYPES)
        and _function_identity(node) not in SAFE_SOURCELESS_FUNCTION_NAMES
    }
    return sorted(unsafe_names)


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
        identity
        for identity in (
            _function_identity(node) for node in expression.walk() if isinstance(node, exp.Func)
        )
        if identity in FORBIDDEN_FUNCTION_NAMES
    ]
    if forbidden_functions:
        return SQLValidationResult(
            is_valid=False,
            errors=[
                "Forbidden SQL function(s): "
                f"{', '.join(sorted(set(forbidden_functions)))}",
            ],
        )

    sourceless_functions = unsafe_sourceless_functions(expression)
    if sourceless_functions:
        return SQLValidationResult(
            is_valid=False,
            errors=[
                "A query that reads no table may only call known-safe functions. "
                f"Unrecognized function(s): {', '.join(sourceless_functions)}",
            ],
        )

    return SQLValidationResult(is_valid=True)
