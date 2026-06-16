from __future__ import annotations

import smtplib
from email.message import EmailMessage
from html import escape

from sql_assistant.core.config import Settings

# Email-safe palette (inline styles only; email clients strip <style> blocks).
_ACCENT = "#e85d3a"
_TEXT = "#211f1a"
_MUTED = "#6b6459"
_BG = "#f7f5ef"
_SURFACE = "#ffffff"
_BORDER = "#e7e2d8"


def _email_shell(heading: str, inner_html: str) -> str:
    """Wrap email body content in the branded, table-based HTML shell."""

    return (
        '<!doctype html><html><body style="margin:0;padding:0;background:' + _BG + ';">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:' + _BG + ';padding:32px 16px;"><tr><td align="center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="max-width:480px;background:' + _SURFACE + ";border:1px solid " + _BORDER + ";"
        'border-radius:12px;overflow:hidden;font-family:Helvetica,Arial,sans-serif;">'
        '<tr><td style="padding:20px 28px;border-bottom:1px solid ' + _BORDER + ';">'
        '<span style="display:inline-block;width:24px;height:24px;line-height:24px;'
        "text-align:center;background:" + _ACCENT + ";color:#fff;border-radius:6px;"
        'font-weight:700;font-family:monospace;vertical-align:middle;">S</span>'
        '<span style="font-weight:700;color:' + _TEXT + ";font-size:15px;"
        'vertical-align:middle;margin-left:8px;">SQL Assistant</span></td></tr>'
        '<tr><td style="padding:28px;">'
        '<h1 style="margin:0 0 16px;font-size:18px;color:' + _TEXT + ';">' + heading + "</h1>"
        + inner_html
        + '</td></tr><tr><td style="padding:18px 28px;border-top:1px solid ' + _BORDER + ";"
        "color:" + _MUTED + ';font-size:12px;font-family:Helvetica,Arial,sans-serif;">'
        "If you did not request this email, you can safely ignore it."
        "</td></tr></table></td></tr></table></body></html>"
    )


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
    inner = (
        '<p style="margin:0 0 18px;color:' + _MUTED + ';font-size:14px;line-height:1.5;">'
        "Use this code to finish creating your SQL Assistant account. It expires soon.</p>"
        '<div style="padding:18px;text-align:center;background:' + _BG + ";border:1px solid "
        + _BORDER
        + ";border-radius:8px;font-family:'Courier New',monospace;font-size:30px;"
        "font-weight:700;letter-spacing:8px;color:" + _TEXT + ';">'
        + escape(verification_code)
        + "</div>"
    )
    message.add_alternative(
        _email_shell("Verify your account", inner), subtype="html"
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
    safe_url = escape(invitation_url, quote=True)
    inner = (
        '<p style="margin:0 0 20px;color:' + _MUTED + ';font-size:14px;line-height:1.6;">'
        "<strong style=\"color:" + _TEXT + ';">' + escape(inviter_email) + "</strong>"
        " invited you to join <strong style=\"color:" + _TEXT + ';">'
        + escape(workspace_name)
        + "</strong> as <strong style=\"color:" + _TEXT + ';">' + escape(role) + "</strong>."
        "</p>"
        '<a href="' + safe_url + '" style="display:inline-block;padding:12px 22px;background:'
        + _ACCENT
        + ';color:#fff;text-decoration:none;border-radius:6px;font-weight:700;font-size:14px;">'
        "Open invitation</a>"
        '<p style="margin:18px 0 0;color:' + _MUTED + ";font-size:12px;line-height:1.5;"
        'word-break:break-all;">Or paste this link into your browser:<br>' + safe_url + "</p>"
    )
    message.add_alternative(
        _email_shell("You've been invited", inner), subtype="html"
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
