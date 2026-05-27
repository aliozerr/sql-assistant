from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.security import verify_password
from sql_assistant.auth.service import (
    DuplicateUserEmailError,
    WeakPasswordError,
    authenticate_user,
    create_user,
    get_user_by_email,
    get_user_by_id,
    normalize_email,
    validate_password_policy,
)
from sql_assistant.db.base import Base
from sql_assistant.platform.models import User


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_normalize_email_strips_whitespace_and_lowercases() -> None:
    assert normalize_email("  ADA@Example.COM ") == "ada@example.com"


def test_create_user_hashes_password_and_normalizes_email(session: Session) -> None:
    user = create_user(
        session,
        email="  ADA@Example.COM ",
        password="Correct-password1!",
        full_name="Ada Lovelace",
    )

    assert user.email == "ada@example.com"
    assert user.full_name == "Ada Lovelace"
    assert user.hashed_password is not None
    assert user.hashed_password != "Correct-password1!"
    assert verify_password("Correct-password1!", user.hashed_password) is True


def test_create_user_rejects_duplicate_normalized_email(session: Session) -> None:
    create_user(session, email="ada@example.com", password="First-password1!")

    with pytest.raises(DuplicateUserEmailError):
        create_user(session, email=" ADA@example.com ", password="Second-password1!")


@pytest.mark.parametrize(
    "password",
    [
        "Short1!",
        "lowercase-password1!",
        "NoNumberPassword!",
        "NoSpecialPassword1",
    ],
)
def test_validate_password_policy_rejects_weak_passwords(password: str) -> None:
    with pytest.raises(WeakPasswordError):
        validate_password_policy(password)


def test_validate_password_policy_accepts_strong_password() -> None:
    validate_password_policy("Correct-password1!")


def test_get_user_by_email_uses_normalized_lookup(session: Session) -> None:
    created_user = create_user(session, email="ada@example.com", password="Correct-password1!")

    found_user = get_user_by_email(session, " ADA@EXAMPLE.COM ")

    assert found_user == created_user


def test_get_user_by_id_returns_existing_user(session: Session) -> None:
    created_user = create_user(session, email="ada@example.com", password="Correct-password1!")

    found_user = get_user_by_id(session, created_user.id)

    assert found_user == created_user


def test_authenticate_user_returns_user_for_valid_credentials(session: Session) -> None:
    created_user = create_user(session, email="ada@example.com", password="Correct-password1!")

    authenticated_user = authenticate_user(session, "ada@example.com", "Correct-password1!")

    assert authenticated_user == created_user


def test_authenticate_user_returns_none_for_invalid_password(session: Session) -> None:
    create_user(session, email="ada@example.com", password="Correct-password1!")

    authenticated_user = authenticate_user(session, "ada@example.com", "wrong-password")

    assert authenticated_user is None


def test_authenticate_user_returns_none_for_inactive_user(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    user.is_active = False
    session.flush()

    authenticated_user = authenticate_user(session, "ada@example.com", "Correct-password1!")

    assert authenticated_user is None


def test_authenticate_user_returns_none_for_oauth_only_user(session: Session) -> None:
    session.add(User(email="google@example.com", hashed_password=None))
    session.flush()

    authenticated_user = authenticate_user(session, "google@example.com", "irrelevant")

    assert authenticated_user is None
