from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, case, select, update
from sqlalchemy.orm import Session

from sql_assistant.auth.refresh_tokens import as_utc_datetime
from sql_assistant.core.config import Settings
from sql_assistant.platform.models import EmailVerificationCode, User

DEFAULT_MAX_EMAIL_VERIFICATION_ATTEMPTS = 5


def generate_email_verification_code() -> str:
    """Generate a six-digit verification code for email confirmation."""

    return f"{secrets.randbelow(1_000_000):06d}"


def hash_email_verification_code(code: str) -> str:
    """Hash an email verification code for database storage."""

    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def create_email_verification_code(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime | None = None,
    code: str | None = None,
) -> tuple[str, EmailVerificationCode]:
    """Create a fresh verification code and expire older active codes."""

    issued_at = now or datetime.now(UTC)
    raw_code = code or generate_email_verification_code()
    expire_active_email_verification_codes(session, user, now=issued_at)

    verification_code = EmailVerificationCode(
        user=user,
        code_hash=hash_email_verification_code(raw_code),
        expires_at=issued_at
        + timedelta(minutes=settings.email_verification_code_expire_minutes),
    )
    session.add(verification_code)
    session.flush()
    return raw_code, verification_code


def expire_active_email_verification_codes(
    session: Session,
    user: User,
    now: datetime | None = None,
) -> None:
    """Mark active verification codes for a user as consumed."""

    consumed_at = now or datetime.now(UTC)
    statement = select(EmailVerificationCode).where(
        EmailVerificationCode.user_id == user.id,
        EmailVerificationCode.consumed_at.is_(None),
    )
    for verification_code in session.scalars(statement):
        verification_code.consumed_at = consumed_at
    session.flush()


def get_valid_email_verification_code(
    session: Session,
    user: User,
    code: str,
    now: datetime | None = None,
) -> EmailVerificationCode | None:
    """Return a matching active verification code when it is still valid."""

    checked_at = now or datetime.now(UTC)
    statement = select(EmailVerificationCode).where(
        EmailVerificationCode.user_id == user.id,
        EmailVerificationCode.code_hash == hash_email_verification_code(code),
    )
    verification_code = session.scalars(statement).one_or_none()
    if verification_code is None or verification_code.consumed_at is not None:
        return None

    expires_at = as_utc_datetime(verification_code.expires_at)
    if expires_at <= checked_at:
        return None
    return verification_code


def get_active_email_verification_code(
    session: Session,
    user: User,
    now: datetime | None = None,
) -> EmailVerificationCode | None:
    """Return the user's current active (unconsumed, unexpired) verification code.

    Lookup is keyed on the user, not the submitted code, so failed attempts can
    be counted against the single active code regardless of the guessed value.
    """

    checked_at = now or datetime.now(UTC)
    statement = (
        select(EmailVerificationCode)
        .where(
            EmailVerificationCode.user_id == user.id,
            EmailVerificationCode.consumed_at.is_(None),
        )
        .order_by(
            EmailVerificationCode.created_at.desc(),
            EmailVerificationCode.id.desc(),
        )
    )
    for verification_code in session.scalars(statement):
        if as_utc_datetime(verification_code.expires_at) > checked_at:
            return verification_code
    return None


def verify_user_email_code(
    session: Session,
    user: User,
    code: str,
    now: datetime | None = None,
    *,
    max_attempts: int = DEFAULT_MAX_EMAIL_VERIFICATION_ATTEMPTS,
) -> bool:
    """Verify a user's email when the submitted code is valid.

    Wrong guesses against the active code are counted; once ``max_attempts`` is
    reached the code is consumed (burned) so the 6-digit space cannot be
    exhausted within the validity window. Failed-attempt updates are conditional
    database operations, preventing concurrent requests from losing increments.
    The user must then request a new code.
    """

    verified_at = now or datetime.now(UTC)
    verification_code = get_active_email_verification_code(session, user, now=verified_at)
    if verification_code is None:
        return False

    submitted_hash = hash_email_verification_code(code)
    if hmac.compare_digest(verification_code.code_hash, submitted_hash):
        consumed_code = cast(
            CursorResult[Any],
            session.execute(
                update(EmailVerificationCode)
                .where(
                    EmailVerificationCode.id == verification_code.id,
                    EmailVerificationCode.consumed_at.is_(None),
                )
                .values(consumed_at=verified_at)
            ),
        )
        if consumed_code.rowcount != 1:
            session.expire(verification_code)
            return False

        user.email_verified_at = verified_at
        session.flush()
        return True

    attempt_limit = max(1, max_attempts)
    next_attempt_count = EmailVerificationCode.attempt_count + 1
    counted_attempt = cast(
        CursorResult[Any],
        session.execute(
            update(EmailVerificationCode)
            .where(
                EmailVerificationCode.id == verification_code.id,
                EmailVerificationCode.consumed_at.is_(None),
            )
            .values(
                attempt_count=next_attempt_count,
                consumed_at=case(
                    (next_attempt_count >= attempt_limit, verified_at),
                    else_=None,
                ),
            )
        ),
    )
    if counted_attempt.rowcount == 1:
        session.refresh(verification_code)
    else:
        session.expire(verification_code)
    return False
