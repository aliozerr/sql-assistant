from __future__ import annotations

import smtplib
from email.message import EmailMessage

from sql_assistant.core.config import Settings


class EmailDeliveryConfigurationError(RuntimeError):
    """Raised when email delivery is required but SMTP is not configured."""


class EmailDeliveryError(RuntimeError):
    """Raised when a configured SMTP server cannot deliver an email."""


def is_email_delivery_configured(settings: Settings) -> bool:
    """Return whether SMTP settings are complete enough to send emails."""

    return bool(settings.smtp_host and settings.email_from_address)


def is_local_email_environment(settings: Settings) -> bool:
    """Return whether missing SMTP delivery may be tolerated for local testing."""

    return settings.app_env.lower() in {"local", "development", "test"}


def build_email_verification_message(
    settings: Settings,
    recipient_email: str,
    verification_code: str,
) -> EmailMessage:
    """Build the email message used for account verification."""

    if not settings.email_from_address:
        raise EmailDeliveryConfigurationError("EMAIL_FROM_ADDRESS must be configured.")

    message = EmailMessage()
    message["Subject"] = "Verify your SQL Assistant account"
    message["From"] = settings.email_from_address
    message["To"] = recipient_email
    message.set_content(
        "\n".join(
            [
                "Use this verification code to finish creating your SQL Assistant account:",
                "",
                verification_code,
                "",
                "This code expires soon. If you did not request this email, you can ignore it.",
            ]
        )
    )
    return message


def build_workspace_invitation_url(settings: Settings, invitation_token: str) -> str:
    """Build the frontend URL used by workspace invitation emails."""

    return f"{settings.frontend_base_url.rstrip('/')}/#invite/{invitation_token}"


def build_workspace_invitation_message(
    settings: Settings,
    *,
    recipient_email: str,
    workspace_name: str,
    inviter_email: str,
    role: str,
    invitation_token: str,
) -> EmailMessage:
    """Build the email message used for workspace invitations."""

    if not settings.email_from_address:
        raise EmailDeliveryConfigurationError("EMAIL_FROM_ADDRESS must be configured.")

    invitation_url = build_workspace_invitation_url(settings, invitation_token)
    message = EmailMessage()
    message["Subject"] = f"You have been invited to {workspace_name} on SQL Assistant"
    message["From"] = settings.email_from_address
    message["To"] = recipient_email
    message.set_content(
        "\n".join(
            [
                f"{inviter_email} invited you to join {workspace_name} on SQL Assistant.",
                "",
                f"Role: {role}",
                "",
                "Open this invitation link to sign in or create an account:",
                invitation_url,
                "",
                (
                    "This invitation expires soon. If you did not expect this email, "
                    "you can ignore it."
                ),
            ]
        )
    )
    return message


def send_email_verification_code(
    settings: Settings,
    recipient_email: str,
    verification_code: str,
) -> bool:
    """Send a verification code by SMTP, or skip only in local/test environments."""

    if not is_email_delivery_configured(settings):
        if is_local_email_environment(settings):
            return False
        raise EmailDeliveryConfigurationError("SMTP email delivery is not configured.")
    message = build_email_verification_message(settings, recipient_email, verification_code)
    return _send_email_message(settings, message)


def send_workspace_invitation_email(
    settings: Settings,
    *,
    recipient_email: str,
    workspace_name: str,
    inviter_email: str,
    role: str,
    invitation_token: str,
) -> bool:
    """Send a workspace invitation by SMTP, or skip only in local/test environments."""

    if not is_email_delivery_configured(settings):
        if is_local_email_environment(settings):
            return False
        raise EmailDeliveryConfigurationError("SMTP email delivery is not configured.")
    message = build_workspace_invitation_message(
        settings,
        recipient_email=recipient_email,
        workspace_name=workspace_name,
        inviter_email=inviter_email,
        role=role,
        invitation_token=invitation_token,
    )
    return _send_email_message(settings, message)


def _send_email_message(settings: Settings, message: EmailMessage) -> bool:
    """Send an email message through the configured SMTP server."""

    smtp_host = settings.smtp_host
    if smtp_host is None:
        raise EmailDeliveryConfigurationError("SMTP email delivery is not configured.")

    try:
        with smtplib.SMTP(smtp_host, settings.smtp_port, timeout=10) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_username and settings.smtp_password:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)
    except OSError as error:
        raise EmailDeliveryError("Could not send email.") from error

    return True
