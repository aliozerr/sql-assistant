import pytest
from pydantic import ValidationError

from sql_assistant.core.config import Settings


def test_settings_allow_placeholder_secrets_in_local_environment() -> None:
    settings = Settings(
        app_env="local",
        jwt_secret_key="change-me-before-use",
        fernet_key="change-me-before-use",
    )

    assert settings.jwt_secret_key == "change-me-before-use"
    assert settings.fernet_key == "change-me-before-use"


def test_settings_default_visualization_planner_limits_are_bounded() -> None:
    assert Settings.model_fields["visualization_planner_llm_enabled"].default is True
    assert Settings.model_fields["visualization_planner_max_result_rows"].default == 5
    assert Settings.model_fields["visualization_planner_max_tokens"].default == 1200
    assert Settings.model_fields["visualization_planner_timeout_seconds"].default == 30.0
    assert Settings.model_fields["openai_compatible_json_mode_enabled"].default is False
    assert Settings.model_fields["query_pipeline_timeout_seconds"].default == 90.0
    assert Settings.model_fields["sql_generation_max_tokens"].default == 3000
    assert Settings.model_fields["sql_generation_timeout_seconds"].default == 40.0
    assert Settings.model_fields["sql_generation_include_routine_context"].default is False
    assert Settings.model_fields["query_execution_timeout_seconds"].default == 15
    assert Settings.model_fields["answer_synthesis_timeout_seconds"].default == 35.0


def test_settings_reject_placeholder_secrets_outside_development() -> None:
    with pytest.raises(ValidationError, match="must be configured"):
        Settings(app_env="production")


def test_settings_reject_blank_jwt_secret_outside_development() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY and FERNET_KEY"):
        Settings(
            app_env="production",
            jwt_secret_key=" ",
            fernet_key="test-fernet-key-with-at-least-32-bytes",
            reload=False,
            enable_docs=False,
            frontend_base_url="https://app.example.com",
            database_url="postgresql+psycopg://sql:secret@db.example.com/sql_assistant",
        )


def test_settings_reject_short_jwt_secret_outside_development() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY must be at least"):
        Settings(
            app_env="production",
            jwt_secret_key="short",
            fernet_key="test-fernet-key-with-at-least-32-bytes",
            reload=False,
            enable_docs=False,
            frontend_base_url="https://app.example.com",
            database_url="postgresql+psycopg://sql:secret@db.example.com/sql_assistant",
        )


def test_settings_reject_blank_fernet_key_outside_development() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY and FERNET_KEY"):
        Settings(
            app_env="production",
            jwt_secret_key="test-secret-with-at-least-32-bytes",
            fernet_key=" ",
            reload=False,
            enable_docs=False,
            frontend_base_url="https://app.example.com",
            database_url="postgresql+psycopg://sql:secret@db.example.com/sql_assistant",
        )


def test_settings_reject_short_fernet_key_outside_development() -> None:
    with pytest.raises(ValidationError, match="FERNET_KEY must be at least"):
        Settings(
            app_env="production",
            jwt_secret_key="test-secret-with-at-least-32-bytes",
            fernet_key="short",
            reload=False,
            enable_docs=False,
            frontend_base_url="https://app.example.com",
            database_url="postgresql+psycopg://sql:secret@db.example.com/sql_assistant",
        )


def test_settings_reject_reload_outside_development() -> None:
    with pytest.raises(ValidationError, match="RELOAD must be disabled"):
        Settings(
            app_env="production",
            jwt_secret_key="test-secret-with-at-least-32-bytes",
            fernet_key="test-fernet-key-with-at-least-32-bytes",
            reload=True,
            enable_docs=False,
        )


def test_settings_reject_docs_outside_development() -> None:
    with pytest.raises(ValidationError, match="ENABLE_DOCS must be disabled"):
        Settings(
            app_env="production",
            jwt_secret_key="test-secret-with-at-least-32-bytes",
            fernet_key="test-fernet-key-with-at-least-32-bytes",
            reload=False,
            enable_docs=True,
        )


def test_settings_reject_local_frontend_url_outside_development() -> None:
    with pytest.raises(ValidationError, match="FRONTEND_BASE_URL"):
        Settings(
            app_env="production",
            jwt_secret_key="test-secret-with-at-least-32-bytes",
            fernet_key="test-fernet-key-with-at-least-32-bytes",
            reload=False,
            enable_docs=False,
            frontend_base_url="http://127.0.0.1:5173",
        )


def test_settings_reject_default_database_url_outside_development() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL must be configured"):
        Settings(
            app_env="production",
            jwt_secret_key="test-secret-with-at-least-32-bytes",
            fernet_key="test-fernet-key-with-at-least-32-bytes",
            reload=False,
            enable_docs=False,
            frontend_base_url="https://app.example.com",
            database_url="postgresql+psycopg://postgres:postgres@localhost:5432/sql_assistant",
        )


def test_settings_reject_local_database_url_outside_development() -> None:
    with pytest.raises(ValidationError, match="DATABASE_URL must use a non-localhost"):
        Settings(
            app_env="production",
            jwt_secret_key="test-secret-with-at-least-32-bytes",
            fernet_key="test-fernet-key-with-at-least-32-bytes",
            reload=False,
            enable_docs=False,
            frontend_base_url="https://app.example.com",
            database_url="postgresql+psycopg://sql:secret@127.0.0.1/sql_assistant",
        )


def test_settings_allow_hardened_production_configuration() -> None:
    settings = Settings(
        app_env="production",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        fernet_key="test-fernet-key-with-at-least-32-bytes",
        reload=False,
        enable_docs=False,
        frontend_base_url="https://app.example.com",
        database_url="postgresql+psycopg://sql:secret@db.example.com/sql_assistant",
    )

    assert settings.app_env == "production"
    assert settings.reload is False
    assert settings.enable_docs is False
    assert settings.frontend_base_url == "https://app.example.com"
    assert settings.database_url == "postgresql+psycopg://sql:secret@db.example.com/sql_assistant"
