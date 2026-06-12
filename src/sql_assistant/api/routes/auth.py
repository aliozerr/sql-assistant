from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.auth.email_delivery import (
    EmailDeliveryConfigurationError,
    EmailDeliveryError,
    send_email_verification_code,
)
from sql_assistant.auth.email_verification import (
    create_email_verification_code,
    verify_user_email_code,
)
from sql_assistant.auth.refresh_tokens import (
    create_refresh_token,
    get_valid_refresh_token,
    revoke_refresh_token,
)
from sql_assistant.auth.schemas import (
    EmailVerificationRequest,
    EmailVerificationResponse,
    LoginRequest,
    LogoutRequest,
    LogoutResponse,
    RefreshTokenRequest,
    RegisterRequest,
    RegistrationResponse,
    ResendEmailVerificationRequest,
    TokenResponse,
    UserResponse,
)
from sql_assistant.auth.security import create_access_token
from sql_assistant.auth.service import (
    DuplicateUserEmailError,
    WeakPasswordError,
    create_user,
    get_user_by_email,
    is_user_locked,
    register_failed_login_attempt,
    reset_failed_login_attempts,
    verify_user_password,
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
        email_verified_at=user.email_verified_at,
    )


def should_expose_email_verification_code(settings: Settings) -> bool:
    """Return whether local responses may include a verification code."""

    return settings.app_env.lower() in {"local", "development", "test"}


def deliver_email_verification_code(
    settings: Settings,
    user: User,
    verification_code: str,
) -> bool:
    """Send a verification code or raise an HTTP error when delivery is required."""

    try:
        return send_email_verification_code(settings, user.email, verification_code)
    except EmailDeliveryConfigurationError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Email delivery is not configured.",
        ) from error
    except EmailDeliveryError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Could not send verification email.",
        ) from error


def create_token_response(
    session: Session,
    user: User,
    settings: Settings,
    email_verification_code: str | None = None,
) -> TokenResponse:
    """Create an access and refresh token response for an authenticated user."""

    access_token = create_access_token(str(user.id), settings)
    refresh_token, _refresh_token_record = create_refresh_token(session, user, settings)
    exposed_verification_code = (
        email_verification_code if should_expose_email_verification_code(settings) else None
    )
    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        user=to_user_response(user),
        email_verification_required=user.email_verified_at is None,
        email_verification_code=exposed_verification_code,
    )


@router.post(
    "/register",
    response_model=RegistrationResponse,
    status_code=status.HTTP_201_CREATED,
)
def register(
    payload: RegisterRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> RegistrationResponse:
    """Register a password-based user.

    The response is token-less and identical for new and already-registered
    emails so registration does not leak account existence. New users receive a
    verification code and must verify their email (which issues tokens) to sign
    in. A weak password is rejected the same way regardless of email existence
    (password is validated before the duplicate check in create_user).
    """

    try:
        user = create_user(
            session,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
        )
    except WeakPasswordError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except DuplicateUserEmailError:
        # Do not reveal that the email is already registered; return the same
        # shape as a fresh registration and leave the existing account untouched.
        session.rollback()
        return RegistrationResponse(email_verification_required=True)

    email_verification_code, _verification_record = create_email_verification_code(
        session,
        user,
        settings,
    )
    email_sent = deliver_email_verification_code(settings, user, email_verification_code)
    create_audit_log(session, event_type="auth.registered", user=user)
    create_audit_log(
        session,
        event_type="auth.email_verification_code_created",
        user=user,
        metadata={"email_sent": email_sent},
    )
    exposed_verification_code = (
        email_verification_code if should_expose_email_verification_code(settings) else None
    )
    session.commit()
    return RegistrationResponse(
        email_verification_required=True,
        email_verification_code=exposed_verification_code,
    )


@router.post("/verify-email", response_model=TokenResponse)
def verify_email(
    payload: EmailVerificationRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Verify a user's email with a one-time code and return a token pair."""

    user = get_user_by_email(session, payload.email)
    if user is None or not verify_user_email_code(
        session,
        user,
        payload.code,
        max_attempts=settings.email_verification_max_attempts,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )

    create_audit_log(session, event_type="auth.email_verified", user=user)
    token_response = create_token_response(session, user, settings)
    session.commit()
    return token_response


@router.post("/verify-email/resend", response_model=EmailVerificationResponse)
def resend_email_verification(
    payload: ResendEmailVerificationRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> EmailVerificationResponse:
    """Create a fresh verification code without revealing whether an email exists."""

    user = get_user_by_email(session, payload.email)
    verification_code = None
    if user is not None and user.email_verified_at is None:
        verification_code, _verification_record = create_email_verification_code(
            session,
            user,
            settings,
        )
        email_sent = deliver_email_verification_code(settings, user, verification_code)
        create_audit_log(
            session,
            event_type="auth.email_verification_code_created",
            user=user,
            metadata={"email_sent": email_sent},
        )

    session.commit()
    exposed_verification_code = (
        verification_code if should_expose_email_verification_code(settings) else None
    )
    return EmailVerificationResponse(
        sent=True,
        email_verification_code=exposed_verification_code,
    )


def _invalid_credentials_error() -> HTTPException:
    """Return a generic authentication error that does not leak account state."""

    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password.",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Authenticate a password-based user and return an access token."""

    now = datetime.now(UTC)
    user = get_user_by_email(session, payload.email)

    # Reject locked accounts before verifying the password. The response is the
    # same generic 401 as a bad password so lockout state is not an oracle.
    if user is not None and is_user_locked(user, now):
        create_audit_log(session, event_type="auth.login_locked", user=user)
        session.commit()
        raise _invalid_credentials_error()

    authenticated_user = verify_user_password(user, payload.password)
    if authenticated_user is None:
        if user is not None:
            locked = register_failed_login_attempt(
                user,
                now,
                max_attempts=settings.login_max_failed_attempts,
                lockout_minutes=settings.login_lockout_minutes,
            )
            create_audit_log(
                session,
                event_type="auth.login_locked" if locked else "auth.login_failed",
                user=user,
            )
            session.commit()
        raise _invalid_credentials_error()

    reset_failed_login_attempts(authenticated_user)
    create_audit_log(session, event_type="auth.login", user=authenticated_user)
    token_response = create_token_response(session, authenticated_user, settings)
    session.commit()
    return token_response


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    payload: RefreshTokenRequest,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TokenResponse:
    """Exchange a valid refresh token for a new token pair."""

    refresh_token = get_valid_refresh_token(session, payload.refresh_token, lock=True)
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
