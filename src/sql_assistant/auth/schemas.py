from __future__ import annotations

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


class TokenResponse(BaseModel):
    """Access token response returned after successful authentication."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserResponse


class RefreshTokenRequest(BaseModel):
    """Payload for refreshing an access token."""

    refresh_token: str = Field(min_length=32)


class LogoutRequest(BaseModel):
    """Payload for revoking a refresh token."""

    refresh_token: str = Field(min_length=32)


class LogoutResponse(BaseModel):
    """Response returned after logout."""

    revoked: bool
