from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

from sql_assistant.platform.models import PlatformRole


class RegisterRequest(BaseModel):
    """Payload for password-based user registration."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=256)
    full_name: str | None = Field(default=None, max_length=255)


class LoginRequest(BaseModel):
    """Payload for password-based user login."""

    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=8, max_length=256)


class UserResponse(BaseModel):
    """Public user fields returned by auth endpoints."""

    id: UUID
    email: str
    full_name: str | None
    platform_role: PlatformRole
    is_active: bool
    email_verified_at: datetime | None


class TokenResponse(BaseModel):
    """Access token response returned after successful authentication."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse
    email_verification_required: bool = False
    email_verification_code: str | None = None


class RegistrationResponse(BaseModel):
    """Response returned after registration.

    Deliberately token-less and identical for new and already-registered emails
    so registration does not reveal whether an account exists. New users must
    verify their email (which issues tokens) before they are signed in.
    """

    email_verification_required: bool = True
    email_verification_code: str | None = None


class EmailVerificationRequest(BaseModel):
    """Payload for verifying an email with a one-time code."""

    email: str = Field(min_length=3, max_length=320)
    code: str = Field(min_length=6, max_length=6)


class ResendEmailVerificationRequest(BaseModel):
    """Payload for requesting a fresh email verification code."""

    email: str = Field(min_length=3, max_length=320)


class EmailVerificationResponse(BaseModel):
    """Response returned after creating or verifying an email code."""

    sent: bool | None = None
    verified: bool | None = None
    email_verification_required: bool = True
    email_verification_code: str | None = None


class RefreshTokenRequest(BaseModel):
    """Payload for refreshing an access token."""

    refresh_token: str = Field(min_length=32)


class LogoutRequest(BaseModel):
    """Payload for revoking a refresh token."""

    refresh_token: str = Field(min_length=32)


class LogoutResponse(BaseModel):
    """Response returned after logout."""

    revoked: bool
