from sql_assistant.sql.validator import validate_readonly_sql


def test_select_is_valid() -> None:
    result = validate_readonly_sql("select id, name from users", dialect="postgres")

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
