from sql_assistant.sql.validator import validate_readonly_sql


def test_select_is_valid() -> None:
    result = validate_readonly_sql("select id, name from users", dialect="postgres")

    assert result.is_valid
    assert result.errors == []


def test_aggregate_function_is_valid() -> None:
    result = validate_readonly_sql(
        "select country, sum(revenue) from orders group by country",
        dialect="postgres",
    )

    assert result.is_valid
    assert result.errors == []


def test_delete_is_rejected() -> None:
    result = validate_readonly_sql("delete from users", dialect="postgres")

    assert not result.is_valid
    assert result.errors


def test_select_into_is_rejected() -> None:
    result = validate_readonly_sql(
        "select * into archived_users from users",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "into" in result.errors[0]


def test_select_for_update_is_rejected() -> None:
    result = validate_readonly_sql("select * from users for update", dialect="postgres")

    assert not result.is_valid
    assert "lock" in result.errors[0]


def test_sleep_function_is_rejected() -> None:
    result = validate_readonly_sql("select pg_sleep(1)", dialect="postgres")

    assert not result.is_valid
    assert "pg_sleep" in result.errors[0]


def test_dblink_connection_functions_are_rejected() -> None:
    for function_call in ("dblink_connect('h')", "dblink_connect_u('h')", "dblink_disconnect()"):
        result = validate_readonly_sql(f"select {function_call}", dialect="postgres")
        assert not result.is_valid, function_call


def test_postgres_backend_termination_function_is_rejected() -> None:
    result = validate_readonly_sql(
        "select pg_terminate_backend(pg_backend_pid())",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "pg_terminate_backend" in result.errors[0]


def test_postgres_admin_functions_are_rejected() -> None:
    result = validate_readonly_sql(
        "select pg_cancel_backend(123), pg_reload_conf(), pg_switch_wal()",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "pg_cancel_backend" in result.errors[0]
    assert "pg_reload_conf" in result.errors[0]
    assert "pg_switch_wal" in result.errors[0]


def test_file_read_function_is_rejected() -> None:
    result = validate_readonly_sql("select load_file('/etc/passwd')", dialect="mysql")

    assert not result.is_valid
    assert "load_file" in result.errors[0]


def test_mysql_lock_function_is_rejected() -> None:
    result = validate_readonly_sql("select get_lock('sql-assistant', 10)", dialect="mysql")

    assert not result.is_valid
    assert "get_lock" in result.errors[0]


def test_postgres_sequence_side_effect_functions_are_rejected() -> None:
    result = validate_readonly_sql(
        "select nextval('order_id_seq'), setval('order_id_seq', 10)",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "nextval" in result.errors[0]
    assert "setval" in result.errors[0]


def test_postgres_session_state_function_is_rejected() -> None:
    result = validate_readonly_sql(
        "select set_config('search_path', 'public', false)",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "set_config" in result.errors[0]


def test_postgres_side_effecting_admin_functions_are_rejected() -> None:
    result = validate_readonly_sql(
        "select pg_notify('channel', 'message'), "
        "pg_logical_emit_message(false, 'prefix', 'message')",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "pg_logical_emit_message" in result.errors[0]
    assert "pg_notify" in result.errors[0]


def test_query_to_xml_arbitrary_statement_execution_is_rejected() -> None:
    result = validate_readonly_sql(
        "select query_to_xml('DELETE FROM users', true, false, '')",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "query_to_xml" in result.errors[0]


def test_dblink_exec_is_rejected() -> None:
    result = validate_readonly_sql(
        "select dblink_exec('dbname=app', 'DELETE FROM users')",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "dblink_exec" in result.errors[0]


def test_large_object_and_file_access_functions_are_rejected() -> None:
    result = validate_readonly_sql(
        "select lo_get(1), pg_file_write('/tmp/x', 'data', false)",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "lo_get" in result.errors[0]
    assert "pg_file_write" in result.errors[0]


def test_schema_qualified_forbidden_function_is_rejected() -> None:
    result = validate_readonly_sql(
        "select pg_catalog.lo_get(1)",
        dialect="postgres",
    )

    assert not result.is_valid
    assert "lo_get" in result.errors[0]
