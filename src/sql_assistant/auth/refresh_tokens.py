from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.platform.models import RefreshToken, User


def generate_refresh_token() -> str:
    """Generate a URL-safe opaque refresh token."""

    return secrets.token_urlsafe(48)


def hash_refresh_token(token: str) -> str:
    """Hash a refresh token for database storage."""

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def as_utc_datetime(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime."""

    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def create_refresh_token(
    session: Session,
    user: User,
    settings: Settings,
    now: datetime | None = None,
) -> tuple[str, RefreshToken]:
    """Create and store a refresh token for a user."""

    issued_at = now or datetime.now(UTC)
    raw_token = generate_refresh_token()
    refresh_token = RefreshToken(
        user=user,
        token_hash=hash_refresh_token(raw_token),
        expires_at=issued_at + timedelta(days=settings.refresh_token_expire_days),
    )
    session.add(refresh_token)
    session.flush()
    return raw_token, refresh_token


def get_valid_refresh_token(
    session: Session,
    token: str,
    now: datetime | None = None,
    *,
    lock: bool = False,
) -> RefreshToken | None:
    """Return a valid refresh token record for an opaque token.

    When ``lock`` is set the row is selected ``FOR UPDATE`` so that a concurrent
    rotation of the same token serializes on the row: the second caller blocks
    until the first commits and then observes ``revoked_at`` set (rejecting the
    reuse). ``FOR UPDATE`` is a no-op on backends that do not support it (sqlite).
    """

    checked_at = now or datetime.now(UTC)
    statement = select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(token))
    if lock:
        statement = statement.with_for_update()
    refresh_token = session.scalars(statement).one_or_none()
    if refresh_token is None:
        return None
    expires_at = as_utc_datetime(refresh_token.expires_at)
    if refresh_token.revoked_at is not None or expires_at <= checked_at:
        return None
    if not refresh_token.user.is_active:
        return None
    return refresh_token


def revoke_refresh_token(
    session: Session,
    token: str,
    now: datetime | None = None,
) -> bool:
    """Revoke a refresh token when it exists and is not already revoked."""

    statement = select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(token))
    refresh_token = session.scalars(statement).one_or_none()
    if refresh_token is None or refresh_token.revoked_at is not None:
        return False

    refresh_token.revoked_at = now or datetime.now(UTC)
    session.flush()
    return True
