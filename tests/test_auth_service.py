from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.security import verify_password
from sql_assistant.auth.service import (
    DuplicateUserEmailError,
    authenticate_user,
    create_user,
    get_user_by_email,
    get_user_by_id,
    normalize_email,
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
        password="correct-password",
        full_name="Ada Lovelace",
    )

    assert user.email == "ada@example.com"
    assert user.full_name == "Ada Lovelace"
    assert user.hashed_password is not None
    assert user.hashed_password != "correct-password"
    assert verify_password("correct-password", user.hashed_password) is True


def test_create_user_rejects_duplicate_normalized_email(session: Session) -> None:
    create_user(session, email="ada@example.com", password="first-password")

    with pytest.raises(DuplicateUserEmailError):
        create_user(session, email=" ADA@example.com ", password="second-password")


def test_get_user_by_email_uses_normalized_lookup(session: Session) -> None:
    created_user = create_user(session, email="ada@example.com", password="correct-password")

    found_user = get_user_by_email(session, " ADA@EXAMPLE.COM ")

    assert found_user == created_user


def test_get_user_by_id_returns_existing_user(session: Session) -> None:
    created_user = create_user(session, email="ada@example.com", password="correct-password")

    found_user = get_user_by_id(session, created_user.id)

    assert found_user == created_user


def test_authenticate_user_returns_user_for_valid_credentials(session: Session) -> None:
    created_user = create_user(session, email="ada@example.com", password="correct-password")

    authenticated_user = authenticate_user(session, "ada@example.com", "correct-password")

    assert authenticated_user == created_user


def test_authenticate_user_returns_none_for_invalid_password(session: Session) -> None:
    create_user(session, email="ada@example.com", password="correct-password")

    authenticated_user = authenticate_user(session, "ada@example.com", "wrong-password")

    assert authenticated_user is None


def test_authenticate_user_returns_none_for_inactive_user(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="correct-password")
    user.is_active = False
    session.flush()

    authenticated_user = authenticate_user(session, "ada@example.com", "correct-password")

    assert authenticated_user is None


def test_authenticate_user_returns_none_for_oauth_only_user(session: Session) -> None:
    session.add(User(email="google@example.com", hashed_password=None))
    session.flush()

    authenticated_user = authenticate_user(session, "google@example.com", "irrelevant")

    assert authenticated_user is None
