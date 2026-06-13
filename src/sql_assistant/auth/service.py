from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.auth.security import hash_password, verify_password
from sql_assistant.platform.models import PlatformRole, User

# Precomputed hash used to equalize password-verification timing for unknown or
# password-less accounts, so login response time does not reveal whether an
# email is registered (user enumeration via timing).
_DUMMY_PASSWORD_HASH = hash_password("sql-assistant-login-timing-equalizer")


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

    # Validate the password before the duplicate-email check so a weak password
    # is rejected identically whether or not the email already exists (otherwise
    # the password-policy response would leak account existence).
    validate_password_policy(password)
    normalized_email = normalize_email(email)
    if get_user_by_email(session, normalized_email) is not None:
        raise DuplicateUserEmailError("A user with this email already exists.")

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

    return verify_user_password(get_user_by_email(session, email), password)


def verify_user_password(user: User | None, password: str) -> User | None:
    """Verify a password against an already-fetched user with constant-ish timing.

    A password hash is always verified — against a dummy hash for unknown or
    password-less accounts — so the call cost does not reveal whether the email
    is registered.
    """

    candidate_hash = (
        user.hashed_password
        if user is not None and user.hashed_password is not None
        else _DUMMY_PASSWORD_HASH
    )
    password_matches = verify_password(password, candidate_hash)
    if user is None or not user.is_active or user.hashed_password is None:
        return None
    if not password_matches:
        return None
    return user


def is_user_locked(user: User, now: datetime | None = None) -> bool:
    """Return whether the user is within an active login lockout window."""

    if user.locked_until is None:
        return False
    locked_until = user.locked_until
    if locked_until.tzinfo is None:
        locked_until = locked_until.replace(tzinfo=UTC)
    return locked_until > (now or datetime.now(UTC))


def register_failed_login_attempt(
    user: User,
    now: datetime | None = None,
    *,
    max_attempts: int,
    lockout_minutes: int,
) -> bool:
    """Count a failed login; lock the account once the attempt limit is reached.

    Returns ``True`` when this attempt triggered a new lockout.
    """

    occurred_at = now or datetime.now(UTC)
    user.failed_login_count += 1
    if user.failed_login_count >= max(1, max_attempts):
        user.locked_until = occurred_at + timedelta(minutes=lockout_minutes)
        user.failed_login_count = 0
        return True
    return False


def reset_failed_login_attempts(user: User) -> None:
    """Clear the failed-login counter and lockout after a successful login."""

    user.failed_login_count = 0
    user.locked_until = None
