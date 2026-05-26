from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.auth.refresh_tokens import (
    create_refresh_token,
    get_valid_refresh_token,
    revoke_refresh_token,
)
from sql_assistant.auth.schemas import (
    LoginRequest,
    LogoutRequest,
    LogoutResponse,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from sql_assistant.auth.security import create_access_token
from sql_assistant.auth.service import (
    DuplicateUserEmailError,
    WeakPasswordError,
    authenticate_user,
    create_user,
)
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.models import User

router = APIRouter(prefix="/auth", tags=["auth"])


def to_user_response(user: User) -> UserResponse:
    """Convert a user ORM model into a public response model."""

    return UserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        platform_role=user.platform_role,
        is_active=user.is_active,
    )


def create_token_response(session: Session, user: User, settings: Settings) -> TokenResponse:
    """Create an access and refresh token response for an authenticated user."""

    access_token = create_access_token(str(user.id), settings)
    refresh_token, _refresh_token_record = create_refresh_token(session, user, settings)
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=to_user_response(user),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Register a password-based user and return an access token."""

    try:
        user = create_user(
            session,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
        )
    except DuplicateUserEmailError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists.",
        ) from error
    except WeakPasswordError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    create_audit_log(session, event_type="auth.registered", user=user)
    token_response = create_token_response(session, user, settings)
    session.commit()
    return token_response


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Authenticate a password-based user and return an access token."""

    user = authenticate_user(session, payload.email, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    create_audit_log(session, event_type="auth.login", user=user)
    token_response = create_token_response(session, user, settings)
    session.commit()
    return token_response


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    payload: RefreshTokenRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Exchange a valid refresh token for a new token pair."""

    refresh_token = get_valid_refresh_token(session, payload.refresh_token)
    if refresh_token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    revoke_refresh_token(session, payload.refresh_token)
    token_response = create_token_response(session, refresh_token.user, settings)
    session.commit()
    return token_response


@router.post("/logout", response_model=LogoutResponse)
def logout(
    payload: LogoutRequest,
    session: Annotated[Session, Depends(get_db_session)],
) -> LogoutResponse:
    """Revoke a refresh token."""

    refresh_token = get_valid_refresh_token(session, payload.refresh_token)
    user = refresh_token.user if refresh_token is not None else None
    revoked = revoke_refresh_token(session, payload.refresh_token)
    if revoked:
        create_audit_log(session, event_type="auth.logout", user=user)
    session.commit()
    return LogoutResponse(revoked=revoked)


@router.get("/me", response_model=UserResponse)
def me(current_user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    """Return the currently authenticated user."""

    return to_user_response(current_user)
