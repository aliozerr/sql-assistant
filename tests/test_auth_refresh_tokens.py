from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.refresh_tokens import (
    as_utc_datetime,
    create_refresh_token,
    generate_refresh_token,
    get_valid_refresh_token,
    hash_refresh_token,
    revoke_refresh_token,
)
from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(refresh_token_expire_days=14)


def test_generate_refresh_token_returns_distinct_opaque_tokens() -> None:
    first_token = generate_refresh_token()
    second_token = generate_refresh_token()

    assert first_token != second_token
    assert len(first_token) >= 48


def test_hash_refresh_token_returns_sha256_hex_digest() -> None:
    token_hash = hash_refresh_token("plain-token")

    assert token_hash != "plain-token"
    assert len(token_hash) == 64


def test_as_utc_datetime_attaches_utc_to_naive_datetime() -> None:
    naive_datetime = datetime(2026, 5, 24, 12, 0)

    assert as_utc_datetime(naive_datetime) == datetime(2026, 5, 24, 12, 0, tzinfo=UTC)


def test_create_refresh_token_stores_hash_and_expiration(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    now = datetime(2026, 5, 24, 12, 0, tzinfo=UTC)

    raw_token, refresh_token = create_refresh_token(session, user, settings, now=now)

    assert refresh_token.user == user
    assert refresh_token.token_hash == hash_refresh_token(raw_token)
    assert refresh_token.token_hash != raw_token
    assert refresh_token.expires_at == now + timedelta(days=14)
    assert refresh_token.revoked_at is None


def test_get_valid_refresh_token_returns_active_record(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    raw_token, refresh_token = create_refresh_token(session, user, settings)

    found_refresh_token = get_valid_refresh_token(session, raw_token)

    assert found_refresh_token == refresh_token


def test_get_valid_refresh_token_rejects_unknown_token(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    create_refresh_token(session, user, settings)

    assert get_valid_refresh_token(session, "unknown-token") is None


def test_get_valid_refresh_token_rejects_expired_token(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    now = datetime(2026, 5, 24, 12, 0, tzinfo=UTC)
    raw_token, _refresh_token = create_refresh_token(session, user, settings, now=now)

    found_refresh_token = get_valid_refresh_token(session, raw_token, now=now + timedelta(days=15))

    assert found_refresh_token is None


def test_get_valid_refresh_token_rejects_revoked_token(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    raw_token, _refresh_token = create_refresh_token(session, user, settings)
    revoke_refresh_token(session, raw_token)

    found_refresh_token = get_valid_refresh_token(session, raw_token)

    assert found_refresh_token is None


def test_get_valid_refresh_token_rejects_inactive_user(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    raw_token, _refresh_token = create_refresh_token(session, user, settings)
    user.is_active = False
    session.flush()

    found_refresh_token = get_valid_refresh_token(session, raw_token)

    assert found_refresh_token is None


def test_revoke_refresh_token_updates_record_once(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    raw_token, refresh_token = create_refresh_token(session, user, settings)

    first_result = revoke_refresh_token(session, raw_token)
    second_result = revoke_refresh_token(session, raw_token)

    assert first_result is True
    assert second_result is False
    assert refresh_token.revoked_at is not None
