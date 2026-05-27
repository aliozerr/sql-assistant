from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.auth.security import hash_password, verify_password
from sql_assistant.platform.models import PlatformRole, User


class DuplicateUserEmailError(ValueError):
    """Raised when a user email already exists."""


class WeakPasswordError(ValueError):
    """Raised when a password does not meet the registration policy."""


PASSWORD_POLICY_MESSAGE = (
    "Password must be at least 8 characters and include an uppercase letter, "
    "a number, and a special character."
)


def normalize_email(email: str) -> str:
    """Normalize an email address for storage and lookup."""

    return email.strip().lower()


def validate_password_policy(password: str) -> None:
    """Raise an error when a password does not satisfy the registration policy."""

    has_minimum_length = len(password) >= 8
    has_uppercase = any(character.isupper() for character in password)
    has_number = any(character.isdigit() for character in password)
    has_special = any(not character.isalnum() for character in password)

    if not (has_minimum_length and has_uppercase and has_number and has_special):
        raise WeakPasswordError(PASSWORD_POLICY_MESSAGE)


def get_user_by_email(session: Session, email: str) -> User | None:
    """Return a user by normalized email address when it exists."""

    normalized_email = normalize_email(email)
    statement = select(User).where(User.email == normalized_email)
    return session.scalars(statement).one_or_none()


def get_user_by_id(session: Session, user_id: UUID) -> User | None:
    """Return a user by primary key when it exists."""

    return session.get(User, user_id)


def create_user(
    session: Session,
    email: str,
    password: str,
    full_name: str | None = None,
    platform_role: PlatformRole = PlatformRole.USER,
) -> User:
    """Create a password-based user and flush it into the current transaction."""

    normalized_email = normalize_email(email)
    if get_user_by_email(session, normalized_email) is not None:
        raise DuplicateUserEmailError("A user with this email already exists.")
    validate_password_policy(password)

    user = User(
        email=normalized_email,
        hashed_password=hash_password(password),
        full_name=full_name,
        platform_role=platform_role,
    )
    session.add(user)
    session.flush()
    return user


def authenticate_user(session: Session, email: str, password: str) -> User | None:
    """Return an active password-based user when credentials are valid."""

    user = get_user_by_email(session, email)
    if user is None or not user.is_active or user.hashed_password is None:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user
