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


def test_settings_default_visualization_planner_limits_are_small() -> None:
    assert Settings.model_fields["visualization_planner_llm_enabled"].default is False
    assert Settings.model_fields["visualization_planner_max_result_rows"].default == 5
    assert Settings.model_fields["visualization_planner_max_tokens"].default == 300
    assert Settings.model_fields["visualization_planner_timeout_seconds"].default == 5


def test_settings_reject_placeholder_secrets_outside_development() -> None:
    with pytest.raises(ValidationError, match="must be configured"):
        Settings(app_env="production")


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


def test_settings_allow_hardened_production_configuration() -> None:
    settings = Settings(
        app_env="production",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        fernet_key="test-fernet-key-with-at-least-32-bytes",
        reload=False,
        enable_docs=False,
        frontend_base_url="https://app.example.com",
    )

    assert settings.app_env == "production"
    assert settings.reload is False
    assert settings.enable_docs is False
    assert settings.frontend_base_url == "https://app.example.com"
