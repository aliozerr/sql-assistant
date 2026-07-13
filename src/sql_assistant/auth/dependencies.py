from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError
from sqlalchemy.orm import Session

from sql_assistant.auth.security import decode_access_token
from sql_assistant.auth.service import get_user_by_id
from sql_assistant.core.config import LOCAL_APP_ENVS, Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import PlatformRole, User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

# The platform console roles that may read metadata surfaces. ADMIN can also
# mutate; PLATFORM_AUDITOR is strictly read-only.
_PLATFORM_CONSOLE_ROLES = frozenset({PlatformRole.ADMIN, PlatformRole.PLATFORM_AUDITOR})


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Return the authenticated user from a bearer access token.

    Suspension is fail-closed here: ``is_active`` is re-read from the database on
    every request (``get_user_by_id`` does a fresh lookup), so a user deactivated
    after their token was issued is rejected with a generic 401 even though the
    JWT is still cryptographically valid and unexpired.
    """

    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        claims = decode_access_token(token, settings)
        user_id = UUID(claims.subject)
    except (InvalidTokenError, ValueError) as error:
        raise credentials_error from error

    user = get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise credentials_error
    if user.email_verified_at is None and settings.app_env.lower() not in LOCAL_APP_ENVS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email verification is required.",
        )
    return user


def _platform_forbidden_error() -> HTTPException:
    """Return the generic 403 used when a user lacks a platform console role."""

    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Platform console access is required.",
    )


def require_platform_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Return the current user only when they are a platform administrator.

    Gate for every mutating console action. ``PLATFORM_AUDITOR`` is read-only and
    is rejected here with the same 403 as an ordinary user, so the auditor role
    can never mutate platform state.
    """

    if current_user.platform_role != PlatformRole.ADMIN:
        raise _platform_forbidden_error()
    return current_user


def require_platform_console(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """Return the current user only when they may read the platform console.

    Gate for the read-only console surface: ``ADMIN`` and ``PLATFORM_AUDITOR``
    pass; every other user (including ordinary tenant users) is rejected with a
    generic 403.
    """

    if current_user.platform_role not in _PLATFORM_CONSOLE_ROLES:
        raise _platform_forbidden_error()
    return current_user
