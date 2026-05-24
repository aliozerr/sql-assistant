from sql_assistant.sql.validator import validate_readonly_sql


def test_select_is_valid() -> None:
    result = validate_readonly_sql("select id, name from users", dialect="postgres")

    assert result.is_valid
    assert result.errors == []


def test_delete_is_rejected() -> None:
    result = validate_readonly_sql("delete from users", dialect="postgres")

    assert not result.is_valid
    assert result.errors
