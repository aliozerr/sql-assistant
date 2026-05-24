from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, cast

import jwt
from jwt import InvalidTokenError
from passlib.context import CryptContext  # type: ignore[import-untyped]

from sql_assistant.core.config import Settings

JWT_ALGORITHM = "HS256"
TOKEN_TYPE_ACCESS = "access"

_password_context = CryptContext(schemes=["argon2"], deprecated="auto")


@dataclass(frozen=True)
class TokenClaims:
    """Validated access token claims used by auth dependencies."""

    subject: str
    expires_at: datetime


def hash_password(password: str) -> str:
    """Hash a plaintext password with the configured password hasher."""

    return cast(str, _password_context.hash(password))


def verify_password(password: str, hashed_password: str) -> bool:
    """Return whether a plaintext password matches a stored password hash."""

    return cast(bool, _password_context.verify(password, hashed_password))


def create_access_token(
    subject: str,
    settings: Settings,
    now: datetime | None = None,
) -> str:
    """Create a signed JWT access token for the given subject."""

    issued_at = now or datetime.now(UTC)
    expires_at = issued_at + timedelta(minutes=settings.access_token_expire_minutes)
    payload: dict[str, Any] = {
        "sub": subject,
        "typ": TOKEN_TYPE_ACCESS,
        "iat": issued_at,
        "exp": expires_at,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, settings: Settings) -> TokenClaims:
    """Decode and validate a signed JWT access token."""

    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[JWT_ALGORITHM])
    subject = payload.get("sub")
    token_type = payload.get("typ")
    expires_at_timestamp = payload.get("exp")

    if not isinstance(subject, str) or token_type != TOKEN_TYPE_ACCESS:
        raise InvalidTokenError("Invalid access token claims.")
    if not isinstance(expires_at_timestamp, int):
        raise InvalidTokenError("Access token is missing an expiration timestamp.")

    return TokenClaims(
        subject=subject,
        expires_at=datetime.fromtimestamp(expires_at_timestamp, tz=UTC),
    )
