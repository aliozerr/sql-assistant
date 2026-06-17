from __future__ import annotations

import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from typing import Any

import pytest

from sql_assistant.auth.email_delivery import (
    SAVED_REPORT_DIGEST_ROW_LIMIT,
    EmailDeliveryConfigurationError,
    EmailDeliveryError,
    build_email_verification_message,
    build_saved_report_digest_message,
    build_workspace_invitation_message,
    build_workspace_invitation_url,
    is_email_delivery_configured,
    send_email_verification_code,
    send_workspace_invitation_email,
)
from sql_assistant.core.config import Settings


def _digest_csv_attachment(message: EmailMessage) -> EmailMessage | None:
    for part in message.iter_attachments():
        if part.get_content_type() == "text/csv":
            assert isinstance(part, EmailMessage)
            return part
    return None


def _attachment_text(attachment: EmailMessage) -> str:
    content = attachment.get_content()
    return content if isinstance(content, str) else content.decode("utf-8")


def test_digest_attaches_full_result_as_csv() -> None:
    settings = Settings(email_from_address="noreply@example.com")
    rows = [{"name": "Ada, Lovelace", "score": index} for index in range(3)]

    message = build_saved_report_digest_message(
        settings,
        recipient_email="ada@example.com",
        report_name="Top customers",
        question="Who are the top customers?",
        columns=["name", "score"],
        rows=rows,
        row_count=len(rows),
        generated_at=datetime(2026, 6, 17, 8, 30, tzinfo=UTC),
    )

    attachment = _digest_csv_attachment(message)
    assert attachment is not None
    assert attachment.get_filename() == "Top-customers.csv"
    csv_text = _attachment_text(attachment)
    # The comma inside a value must be quoted, and every row must be present.
    assert '"Ada, Lovelace"' in csv_text
    assert csv_text.count("Ada, Lovelace") == 3


def test_digest_notes_attachment_when_rows_truncated() -> None:
    settings = Settings(email_from_address="noreply@example.com")
    row_count = SAVED_REPORT_DIGEST_ROW_LIMIT + 5
    rows = [{"id": index} for index in range(row_count)]

    message = build_saved_report_digest_message(
        settings,
        recipient_email="ada@example.com",
        report_name="All ids",
        question="List ids",
        columns=["id"],
        rows=rows,
        row_count=row_count,
        generated_at=datetime(2026, 6, 17, 8, 30, tzinfo=UTC),
    )

    html = message.get_body(("html",)).get_content()
    assert "All-ids.csv" in html
    assert f"first {SAVED_REPORT_DIGEST_ROW_LIMIT} of {row_count}" in html
    attachment = _digest_csv_attachment(message)
    assert attachment is not None
    # The attachment carries rows beyond the inline cap (id 54 is past row 50).
    assert f"{row_count - 1}" in _attachment_text(attachment)


def test_digest_without_rows_has_no_attachment() -> None:
    settings = Settings(email_from_address="noreply@example.com")

    message = build_saved_report_digest_message(
        settings,
        recipient_email="ada@example.com",
        report_name="Empty",
        question="Nothing",
        columns=["id"],
        rows=[],
        row_count=0,
        generated_at=datetime(2026, 6, 17, 8, 30, tzinfo=UTC),
    )

    assert _digest_csv_attachment(message) is None


def settings_without_smtp(**overrides: object) -> Settings:
    """Create settings that do not inherit SMTP values from local .env."""

    values: dict[str, Any] = {
        "jwt_secret_key": "test-secret-with-at-least-32-bytes",
        "fernet_key": "test-fernet-key-with-at-least-32-bytes",
        "database_url": "postgresql+psycopg://sql:secret@db.example.com/sql_assistant",
        "reload": False,
        "enable_docs": False,
        "frontend_base_url": "https://app.example.com",
        "cors_allowed_origins": ["https://app.example.com"],
        "cors_allowed_origin_regex": None,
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
    assert "123456" in message.get_body(("plain",)).get_content()
    html = message.get_body(("html",)).get_content()
    assert "123456" in html
    assert "SQL Assistant" in html


def test_build_workspace_invitation_url_uses_frontend_base_url() -> None:
    settings = Settings(frontend_base_url="https://app.example.com/")

    invitation_url = build_workspace_invitation_url(settings, "invite-token")

    assert invitation_url == "https://app.example.com/#invite/invite-token"


def test_build_workspace_invitation_message_contains_link_and_role() -> None:
    settings = Settings(
        email_from_address="noreply@example.com",
        frontend_base_url="https://app.example.com",
    )

    message = build_workspace_invitation_message(
        settings,
        recipient_email="member@example.com",
        workspace_name="Ada Analytics",
        inviter_email="owner@example.com",
        role="admin",
        invitation_token="invite-token",
    )

    content = message.get_body(("plain",)).get_content()
    assert message["From"] == "noreply@example.com"
    assert message["To"] == "member@example.com"
    assert "Ada Analytics" in message["Subject"]
    assert "owner@example.com invited you" in content
    assert "Role: admin" in content
    assert "https://app.example.com/#invite/invite-token" in content
    html = message.get_body(("html",)).get_content()
    assert "Ada Analytics" in html
    assert 'href="https://app.example.com/#invite/invite-token"' in html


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


def test_send_workspace_invitation_email_uses_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    sent_messages: list[EmailMessage] = []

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
            return None

        def send_message(self, message: EmailMessage) -> None:
            sent_messages.append(message)

    monkeypatch.setattr(smtplib, "SMTP", FakeSmtp)

    result = send_workspace_invitation_email(
        settings_without_smtp(
            email_from_address="noreply@example.com",
            smtp_host="smtp.example.com",
            frontend_base_url="https://app.example.com",
        ),
        recipient_email="member@example.com",
        workspace_name="Ada Analytics",
        inviter_email="owner@example.com",
        role="member",
        invitation_token="invite-token",
    )

    assert result is True
    assert sent_messages[0]["To"] == "member@example.com"
    assert (
        "https://app.example.com/#invite/invite-token"
        in sent_messages[0].get_body(("plain",)).get_content()
    )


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
