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


def test_settings_reject_placeholder_secrets_outside_development() -> None:
    with pytest.raises(ValidationError, match="must be configured"):
        Settings(app_env="production")
