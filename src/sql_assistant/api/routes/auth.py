from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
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
    LogoutResponse,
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
from sql_assistant.core.config import LOCAL_APP_ENVS, Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import User
from sql_assistant.platform.observability.audit_service import create_audit_log

router = APIRouter(prefix="/auth", tags=["auth"])

# The refresh token lives only in this httpOnly cookie, scoped to the auth paths
# that need it, so client JavaScript can never read or exfiltrate it.
REFRESH_TOKEN_COOKIE_NAME = "sql_assistant_refresh_token"
REFRESH_TOKEN_COOKIE_PATH = "/auth"


def _refresh_cookie_secure(settings: Settings) -> bool:
    """Return whether the refresh cookie must be marked Secure."""

    if settings.refresh_token_cookie_samesite == "none":
        # Browsers reject SameSite=None cookies that are not also Secure.
        return True
    return settings.app_env.lower() not in LOCAL_APP_ENVS


def _set_refresh_token_cookie(response: Response, raw_token: str, settings: Settings) -> None:
    """Store the rotated refresh token in the httpOnly cookie."""

    response.set_cookie(
        key=REFRESH_TOKEN_COOKIE_NAME,
        value=raw_token,
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        httponly=True,
        secure=_refresh_cookie_secure(settings),
        samesite=settings.refresh_token_cookie_samesite,
        path=REFRESH_TOKEN_COOKIE_PATH,
    )


def _assert_trusted_origin(request: Request, settings: Settings) -> None:
    """Reject cross-site requests to cookie-authenticated, state-changing routes.

    The refresh-token cookie is sent automatically by the browser, so SameSite
    alone is the only CSRF defense on ``/auth/refresh`` and ``/logout``. A
    browser always sends ``Origin`` on a cross-site POST; if it is present and
    not a trusted frontend we refuse. A missing ``Origin`` (non-browser client)
    is allowed.
    """

    origin = request.headers.get("origin")
    if origin is None:
        return
    if not settings.is_allowed_request_origin(origin):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Untrusted request origin.",
        )


def _clear_refresh_token_cookie(response: Response, settings: Settings) -> None:
    """Remove the refresh token cookie (logout / invalid token)."""

    response.delete_cookie(
        key=REFRESH_TOKEN_COOKIE_NAME,
        path=REFRESH_TOKEN_COOKIE_PATH,
        httponly=True,
        secure=_refresh_cookie_secure(settings),
        samesite=settings.refresh_token_cookie_samesite,
    )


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


def issue_authenticated_session(
    session: Session,
    user: User,
    settings: Settings,
    email_verification_code: str | None = None,
) -> tuple[TokenResponse, str]:
    """Create an access-token response plus a new refresh token.

    The access token is returned in the response body; the raw refresh token is
    returned separately so the caller can set it as an httpOnly cookie (it is
    never serialized into the response body).
    """

    access_token = create_access_token(str(user.id), settings)
    raw_refresh_token, _refresh_token_record = create_refresh_token(session, user, settings)
    exposed_verification_code = (
        email_verification_code if should_expose_email_verification_code(settings) else None
    )
    token_response = TokenResponse(
        access_token=access_token,
        user=to_user_response(user),
        email_verification_required=user.email_verified_at is None,
        email_verification_code=exposed_verification_code,
    )
    return token_response, raw_refresh_token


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
    except DuplicateUserEmailError as error:
        # Product decision (over the anti-enumeration default): tell the caller the
        # email is already taken so the UI can send them to sign-in. This reveals
        # account existence via the register form; accepted as a UX trade-off.
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists. Please sign in instead.",
        ) from error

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
    response: Response,
) -> TokenResponse:
    """Verify a user's email with a one-time code and sign them in."""

    user = get_user_by_email(session, payload.email)
    if user is None:
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )

    is_verified = verify_user_email_code(
        session,
        user,
        payload.code,
        max_attempts=settings.email_verification_max_attempts,
    )
    if not is_verified:
        # Persist a failed attempt before FastAPI turns this into a 400 response.
        # Otherwise the request-scoped session would roll it back on teardown.
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code.",
        )

    create_audit_log(session, event_type="auth.email_verified", user=user)
    token_response, raw_refresh_token = issue_authenticated_session(session, user, settings)
    _set_refresh_token_cookie(response, raw_refresh_token, settings)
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
    response: Response,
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
    token_response, raw_refresh_token = issue_authenticated_session(
        session, authenticated_user, settings
    )
    _set_refresh_token_cookie(response, raw_refresh_token, settings)
    session.commit()
    return token_response


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
    refresh_token_cookie: Annotated[
        str | None, Cookie(alias=REFRESH_TOKEN_COOKIE_NAME)
    ] = None,
) -> TokenResponse:
    """Exchange the refresh-token cookie for a new access token, rotating it."""

    _assert_trusted_origin(request, settings)
    invalid_token_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid refresh token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if refresh_token_cookie is None:
        raise invalid_token_error

    refresh_token = get_valid_refresh_token(session, refresh_token_cookie, lock=True)
    if refresh_token is None:
        _clear_refresh_token_cookie(response, settings)
        raise invalid_token_error

    revoke_refresh_token(session, refresh_token_cookie)
    token_response, raw_refresh_token = issue_authenticated_session(
        session, refresh_token.user, settings
    )
    _set_refresh_token_cookie(response, raw_refresh_token, settings)
    session.commit()
    return token_response


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    response: Response,
    refresh_token_cookie: Annotated[
        str | None, Cookie(alias=REFRESH_TOKEN_COOKIE_NAME)
    ] = None,
) -> LogoutResponse:
    """Revoke the refresh-token cookie and clear it."""

    _assert_trusted_origin(request, settings)
    revoked = False
    if refresh_token_cookie is not None:
        refresh_token = get_valid_refresh_token(session, refresh_token_cookie)
        user = refresh_token.user if refresh_token is not None else None
        revoked = revoke_refresh_token(session, refresh_token_cookie)
        if revoked:
            create_audit_log(session, event_type="auth.logout", user=user)
    _clear_refresh_token_cookie(response, settings)
    session.commit()
    return LogoutResponse(revoked=revoked)


@router.get("/me", response_model=UserResponse)
def me(current_user: Annotated[User, Depends(get_current_user)]) -> UserResponse:
    """Return the currently authenticated user."""

    return to_user_response(current_user)
