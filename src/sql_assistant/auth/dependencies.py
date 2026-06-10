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
from sql_assistant.platform.models import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> User:
    """Return the authenticated user from a bearer access token."""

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
