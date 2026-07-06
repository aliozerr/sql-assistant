from __future__ import annotations

import smtplib
from datetime import UTC, datetime
from email.message import EmailMessage
from html import escape

from sql_assistant.core.config import Settings
from sql_assistant.platform.reporting.result_export import csv_export_filename, rows_to_csv

# A scheduled digest email shows at most this many result rows inline; the rest
# are summarised by the total row count so the message stays small. The full
# result set always travels as a CSV attachment.
SAVED_REPORT_DIGEST_ROW_LIMIT = 50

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


def _digest_cell_text(value: object) -> str:
    """Render a result cell as a plain string, treating SQL NULL as empty."""

    return "" if value is None else str(value)


def _digest_results_table_html(columns: list[str], rows: list[dict[str, object]]) -> str:
    """Render the capped result set as an email-safe HTML table."""

    header_cells = "".join(
        '<th style="text-align:left;padding:8px 10px;border-bottom:2px solid ' + _BORDER + ";"
        "font-family:monospace;font-size:12px;color:" + _MUTED + ';white-space:nowrap;">'
        + escape(str(column))
        + "</th>"
        for column in columns
    )
    body_rows = "".join(
        "<tr>"
        + "".join(
            '<td style="padding:7px 10px;border-bottom:1px solid ' + _BORDER + ";"
            "font-size:13px;color:" + _TEXT + ';white-space:nowrap;">'
            + escape(_digest_cell_text(row.get(column)))
            + "</td>"
            for column in columns
        )
        + "</tr>"
        for row in rows[:SAVED_REPORT_DIGEST_ROW_LIMIT]
    )
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" '
        'style="width:100%;border-collapse:collapse;background:' + _SURFACE + ';">'
        "<thead><tr>" + header_cells + "</tr></thead><tbody>" + body_rows + "</tbody></table>"
    )


def build_saved_report_digest_message(
    settings: Settings,
    *,
    recipient_email: str,
    report_name: str,
    question: str,
    columns: list[str],
    rows: list[dict[str, object]],
    row_count: int,
    generated_at: datetime,
) -> EmailMessage:
    """Build the scheduled-report digest email for a single recipient."""

    if not settings.email_from_address:
        raise EmailDeliveryConfigurationError("EMAIL_FROM_ADDRESS must be configured.")

    generated_label = generated_at.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")
    message = EmailMessage()
    message["Subject"] = f"SQL Assistant report: {report_name}"
    message["From"] = settings.email_from_address
    message["To"] = recipient_email

    text_lines = [
        f"Scheduled report: {report_name}",
        f"Question: {question}",
        f"Rows: {row_count}",
        f"Generated: {generated_label}",
        "",
        " | ".join(columns) if columns else "(no columns)",
    ]
    for row in rows[:SAVED_REPORT_DIGEST_ROW_LIMIT]:
        text_lines.append(" | ".join(_digest_cell_text(row.get(column)) for column in columns))
    message.set_content("\n".join(text_lines))

    if columns and rows:
        results_html = _digest_results_table_html(columns, rows)
    else:
        results_html = (
            '<p style="margin:0;color:' + _MUTED + ';font-size:14px;">'
            "This run returned no rows.</p>"
        )
    attachment_filename = csv_export_filename(report_name)
    attachment_note_html = ""
    if columns and rows:
        if row_count > SAVED_REPORT_DIGEST_ROW_LIMIT:
            attachment_note_html = (
                '<p style="margin:14px 0 0;color:' + _MUTED + ';font-size:12px;">'
                f"Showing the first {SAVED_REPORT_DIGEST_ROW_LIMIT} of {row_count} rows; "
                "the full result is attached as "
                '<span style="font-family:monospace;">' + escape(attachment_filename) + "</span>."
                "</p>"
            )
        else:
            attachment_note_html = (
                '<p style="margin:14px 0 0;color:' + _MUTED + ';font-size:12px;">'
                "The full result is attached as "
                '<span style="font-family:monospace;">' + escape(attachment_filename) + "</span>."
                "</p>"
            )
    inner = (
        '<p style="margin:0 0 8px;color:' + _TEXT + ';font-size:14px;line-height:1.5;">'
        + escape(question)
        + "</p>"
        '<p style="margin:0 0 18px;color:' + _MUTED + ';font-size:12px;">'
        + f"{row_count} row(s) &middot; {generated_label}"
        + "</p>"
        + results_html
        + attachment_note_html
    )
    message.add_alternative(_email_shell(escape(report_name), inner), subtype="html")
    if columns and rows:
        message.add_attachment(
            rows_to_csv(columns, rows).encode("utf-8"),
            maintype="text",
            subtype="csv",
            filename=attachment_filename,
        )
    return message


def send_saved_report_digest_email(
    settings: Settings,
    *,
    recipients: list[str],
    report_name: str,
    question: str,
    columns: list[str],
    rows: list[dict[str, object]],
    row_count: int,
    generated_at: datetime,
) -> int:
    """Send the digest to each recipient by SMTP, returning the number delivered."""

    if not is_email_delivery_configured(settings):
        raise EmailDeliveryConfigurationError("SMTP email delivery is not configured.")
    delivered = 0
    for recipient in recipients:
        message = build_saved_report_digest_message(
            settings,
            recipient_email=recipient,
            report_name=report_name,
            question=question,
            columns=columns,
            rows=rows,
            row_count=row_count,
            generated_at=generated_at,
        )
        if _send_email_message(settings, message):
            delivered += 1
    return delivered
