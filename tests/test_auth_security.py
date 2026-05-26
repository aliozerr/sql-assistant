from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from jwt import ExpiredSignatureError, InvalidTokenError

from sql_assistant.auth.security import (
    TOKEN_TYPE_ACCESS,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from sql_assistant.core.config import Settings

TEST_SECRET = "test-secret-with-at-least-32-bytes"


def test_hash_password_creates_verifiable_non_plaintext_hash() -> None:
    hashed_password = hash_password("Correct-password1!")

    assert hashed_password != "Correct-password1!"
    assert verify_password("Correct-password1!", hashed_password) is True
    assert verify_password("wrong-password", hashed_password) is False


def test_create_and_decode_access_token_returns_claims() -> None:
    settings = Settings(jwt_secret_key=TEST_SECRET, access_token_expire_minutes=15)
    now = datetime.now(UTC) - timedelta(minutes=1)

    token = create_access_token("user-123", settings, now=now)
    claims = decode_access_token(token, settings)
    expected_expiration = datetime.fromtimestamp(
        int((now + timedelta(minutes=15)).timestamp()),
        UTC,
    )

    assert claims.subject == "user-123"
    assert claims.expires_at == expected_expiration


def test_decode_access_token_rejects_expired_token() -> None:
    settings = Settings(jwt_secret_key=TEST_SECRET, access_token_expire_minutes=-1)
    token = create_access_token("user-123", settings)

    with pytest.raises(ExpiredSignatureError):
        decode_access_token(token, settings)


def test_decode_access_token_rejects_wrong_token_type() -> None:
    settings = Settings(jwt_secret_key=TEST_SECRET)
    token = jwt.encode(
        {"sub": "user-123", "typ": "refresh", "exp": datetime(2026, 5, 24, 12, 15, tzinfo=UTC)},
        settings.jwt_secret_key,
        algorithm="HS256",
    )

    with pytest.raises(InvalidTokenError):
        decode_access_token(token, settings)


def test_create_access_token_sets_access_token_type() -> None:
    settings = Settings(jwt_secret_key=TEST_SECRET)
    token = create_access_token("user-123", settings)
    payload = jwt.decode(token, settings.jwt_secret_key, algorithms=["HS256"])

    assert payload["typ"] == TOKEN_TYPE_ACCESS
