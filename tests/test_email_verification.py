from __future__ import annotations

from collections.abc import Generator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, update
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.email_verification import (
    create_email_verification_code,
    generate_email_verification_code,
    get_valid_email_verification_code,
    hash_email_verification_code,
    verify_user_email_code,
)
from sql_assistant.auth.refresh_tokens import as_utc_datetime
from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.models import EmailVerificationCode


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_generate_email_verification_code_returns_six_digits() -> None:
    code = generate_email_verification_code()

    assert len(code) == 6
    assert code.isdigit()


def test_hash_email_verification_code_returns_sha256_hex_digest() -> None:
    code_hash = hash_email_verification_code("123456")

    assert len(code_hash) == 64
    assert code_hash != "123456"


def test_create_email_verification_code_stores_hash_and_expiration(session: Session) -> None:
    settings = Settings(email_verification_code_expire_minutes=10)
    now = datetime(2026, 5, 27, 12, 0, tzinfo=UTC)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")

    raw_code, verification_code = create_email_verification_code(
        session,
        user,
        settings,
        now=now,
        code="123456",
    )

    assert raw_code == "123456"
    assert verification_code.user == user
    assert verification_code.code_hash == hash_email_verification_code("123456")
    assert verification_code.expires_at == now + timedelta(minutes=10)
    assert verification_code.consumed_at is None


def test_create_email_verification_code_expires_older_active_codes(session: Session) -> None:
    settings = Settings()
    now = datetime(2026, 5, 27, 12, 0, tzinfo=UTC)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    _first_raw_code, first_code = create_email_verification_code(
        session,
        user,
        settings,
        now=now,
        code="111111",
    )

    create_email_verification_code(
        session,
        user,
        settings,
        now=now + timedelta(minutes=1),
        code="222222",
    )

    assert first_code.consumed_at == now + timedelta(minutes=1)


def test_get_valid_email_verification_code_rejects_expired_or_consumed_codes(
    session: Session,
) -> None:
    settings = Settings(email_verification_code_expire_minutes=10)
    now = datetime(2026, 5, 27, 12, 0, tzinfo=UTC)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    create_email_verification_code(session, user, settings, now=now, code="123456")

    valid_code = get_valid_email_verification_code(session, user, "123456", now=now)
    expired_code = get_valid_email_verification_code(
        session,
        user,
        "123456",
        now=now + timedelta(minutes=11),
    )

    assert valid_code is not None
    assert expired_code is None


def test_verify_user_email_code_marks_user_verified(session: Session) -> None:
    settings = Settings()
    now = datetime(2026, 5, 27, 12, 0, tzinfo=UTC)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    create_email_verification_code(session, user, settings, now=now, code="123456")

    result = verify_user_email_code(
        session,
        user,
        "123456",
        now=now + timedelta(minutes=2),
    )

    assert result is True
    assert user.email_verified_at == now + timedelta(minutes=2)
    assert get_valid_email_verification_code(session, user, "123456", now=now) is None


def test_verify_user_email_code_counts_failed_attempts(session: Session) -> None:
    settings = Settings()
    now = datetime(2026, 5, 27, 12, 0, tzinfo=UTC)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    _raw_code, verification_code = create_email_verification_code(
        session, user, settings, now=now, code="123456"
    )

    assert verify_user_email_code(session, user, "000000", now=now, max_attempts=5) is False
    assert verification_code.attempt_count == 1
    assert verification_code.consumed_at is None


def test_verify_user_email_code_counts_from_current_database_value(session: Session) -> None:
    """A stale ORM instance cannot overwrite a concurrent failed-attempt count."""

    settings = Settings()
    now = datetime(2026, 5, 27, 12, 0, tzinfo=UTC)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    _raw_code, verification_code = create_email_verification_code(
        session, user, settings, now=now, code="123456"
    )

    # Simulate another request incrementing this row after our ORM instance was
    # loaded. Disabling session synchronization preserves the stale value locally.
    session.execute(
        update(EmailVerificationCode)
        .where(EmailVerificationCode.id == verification_code.id)
        .values(attempt_count=4)
        .execution_options(synchronize_session=False)
    )
    assert verification_code.attempt_count == 0

    assert verify_user_email_code(session, user, "000000", now=now, max_attempts=5) is False
    assert verification_code.attempt_count == 5
    assert as_utc_datetime(verification_code.consumed_at) == now


def test_verify_user_email_code_burns_code_after_max_attempts(session: Session) -> None:
    settings = Settings()
    now = datetime(2026, 5, 27, 12, 0, tzinfo=UTC)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    _raw_code, verification_code = create_email_verification_code(
        session, user, settings, now=now, code="123456"
    )

    for _ in range(3):
        assert verify_user_email_code(session, user, "000000", now=now, max_attempts=3) is False

    # The code is now burned: even the correct code can no longer verify.
    assert as_utc_datetime(verification_code.consumed_at) == now
    assert verify_user_email_code(session, user, "123456", now=now, max_attempts=3) is False
    assert user.email_verified_at is None
