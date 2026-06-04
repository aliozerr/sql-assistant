from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Any

import pytest

from sql_assistant.auth.email_delivery import (
    EmailDeliveryConfigurationError,
    EmailDeliveryError,
    build_email_verification_message,
    is_email_delivery_configured,
    send_email_verification_code,
)
from sql_assistant.core.config import Settings


def settings_without_smtp(**overrides: object) -> Settings:
    """Create settings that do not inherit SMTP values from local .env."""

    values: dict[str, Any] = {
        "jwt_secret_key": "test-secret-with-at-least-32-bytes",
        "fernet_key": "test-fernet-key",
        "reload": False,
        "enable_docs": False,
        "email_from_address": None,
        "smtp_host": None,
        "smtp_username": None,
        "smtp_password": None,
    }
    values.update(overrides)
    return Settings(**values)


def test_is_email_delivery_configured_requires_host_and_from_address() -> None:
    settings = Settings(smtp_host="smtp.example.com", email_from_address="noreply@example.com")

    assert is_email_delivery_configured(settings) is True
    assert is_email_delivery_configured(
        settings_without_smtp(smtp_host="smtp.example.com"),
    ) is False


def test_build_email_verification_message_contains_code() -> None:
    settings = Settings(email_from_address="noreply@example.com")

    message = build_email_verification_message(settings, "ada@example.com", "123456")

    assert message["From"] == "noreply@example.com"
    assert message["To"] == "ada@example.com"
    assert "123456" in message.get_content()


def test_send_email_verification_code_skips_missing_smtp_in_local() -> None:
    result = send_email_verification_code(
        settings_without_smtp(app_env="local"),
        "ada@example.com",
        "123456",
    )

    assert result is False


def test_send_email_verification_code_requires_smtp_outside_local() -> None:
    with pytest.raises(EmailDeliveryConfigurationError):
        send_email_verification_code(
            settings_without_smtp(app_env="production"),
            "ada@example.com",
            "123456",
        )


def test_send_email_verification_code_uses_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    sent_messages: list[EmailMessage] = []
    login_calls: list[tuple[str, str]] = []
    tls_calls = 0

    class FakeSmtp:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            self.host = host
            self.port = port
            self.timeout = timeout

        def __enter__(self) -> FakeSmtp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def starttls(self) -> None:
            nonlocal tls_calls
            tls_calls += 1

        def login(self, username: str, password: str) -> None:
            login_calls.append((username, password))

        def send_message(self, message: EmailMessage) -> None:
            sent_messages.append(message)

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)

    result = send_email_verification_code(
        Settings(
            email_from_address="noreply@example.com",
            smtp_host="smtp.example.com",
            smtp_username="smtp-user",
            smtp_password="smtp-password",
        ),
        "ada@example.com",
        "123456",
    )

    assert result is True
    assert tls_calls == 1
    assert login_calls == [("smtp-user", "smtp-password")]
    assert sent_messages[0]["To"] == "ada@example.com"


def test_send_email_verification_code_wraps_smtp_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingSmtp:
        def __init__(self, _host: str, _port: int, timeout: int) -> None:
            raise OSError("network down")

    monkeypatch.setattr(smtplib, "SMTP", FailingSmtp)

    with pytest.raises(EmailDeliveryError):
        send_email_verification_code(
            Settings(email_from_address="noreply@example.com", smtp_host="smtp.example.com"),
            "ada@example.com",
            "123456",
        )
