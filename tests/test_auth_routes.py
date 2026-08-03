from __future__ import annotations

from collections.abc import Generator
from typing import cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.api.app import create_app
from sql_assistant.api.routes.auth import REFRESH_TOKEN_COOKIE_NAME
from sql_assistant.auth.security import create_access_token
from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.base import Base
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import AuditLog, EmailVerificationCode, User


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(
        app_env="test",
        jwt_secret_key="test-secret-with-at-least-32-bytes",
        email_from_address=None,
        smtp_host=None,
        smtp_username=None,
        smtp_password=None,
    )


@pytest.fixture
def client(session: Session, settings: Settings) -> Generator[TestClient]:
    app = create_app()

    def override_db_session() -> Generator[Session]:
        yield session

    def override_settings() -> Settings:
        return settings

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[get_settings] = override_settings
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_register_creates_unverified_user_and_requires_verification(
    client: TestClient,
    session: Session,
) -> None:
    response = client.post(
        "/auth/register",
        json={
            "email": " ADA@Example.COM ",
            "password": "Correct-password1!",
            "full_name": "Ada Lovelace",
        },
    )

    assert response.status_code == 201
    body = response.json()
    # Registration is token-less; the user must verify their email to sign in.
    assert body["email_verification_required"] is True
    assert len(body["email_verification_code"]) == 6
    assert "access_token" not in body
    assert "refresh_token" not in body

    user = session.query(User).filter_by(email="ada@example.com").one()
    assert user.full_name == "Ada Lovelace"
    assert user.email_verified_at is None
    assert session.query(AuditLog).filter_by(event_type="auth.registered").count() == 1
    assert (
        session.query(AuditLog)
        .filter_by(event_type="auth.email_verification_code_created")
        .count()
        == 1
    )


def test_register_rejects_existing_email(
    client: TestClient,
    session: Session,
) -> None:
    payload = {"email": "ada@example.com", "password": "Correct-password1!"}

    first_response = client.post("/auth/register", json=payload)
    duplicate_response = client.post(
        "/auth/register",
        json={"email": " ADA@EXAMPLE.COM ", "password": "Correct-password1!"},
    )

    # Product choice: a duplicate (matched on the normalized email) is reported as
    # 409 so the UI can redirect to sign-in. No second account is created.
    assert first_response.status_code == 201
    assert duplicate_response.status_code == 409
    assert "already exists" in duplicate_response.json()["detail"]
    assert session.query(User).filter_by(email="ada@example.com").count() == 1


def test_register_weak_password_rejected_even_for_existing_email(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )

    # "lowercase" passes the length check but fails the policy. It must be rejected
    # with 400 for an existing email too (password is validated before the
    # duplicate check), otherwise the policy response would leak account existence.
    response = client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "lowercase"},
    )

    assert response.status_code == 400


def test_register_rejects_weak_password(client: TestClient) -> None:
    response = client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "weak-password"},
    )

    assert response.status_code == 400
    assert "uppercase letter" in response.json()["detail"]


def test_login_returns_access_token_for_valid_credentials(
    client: TestClient,
    session: Session,
) -> None:
    client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )

    response = client.post(
        "/auth/login",
        json={"email": " ADA@EXAMPLE.COM ", "password": "Correct-password1!"},
    )

    assert response.status_code == 200
    assert response.json()["user"]["email"] == "ada@example.com"
    assert response.json()["access_token"]
    # The refresh token is delivered only as an httpOnly cookie, never in the body.
    assert "refresh_token" not in response.json()
    assert response.cookies.get(REFRESH_TOKEN_COOKIE_NAME)
    assert response.json()["email_verification_required"] is True
    assert session.query(AuditLog).filter_by(event_type="auth.login").count() == 1


def test_verify_email_accepts_current_code_and_returns_tokens(
    client: TestClient,
    session: Session,
) -> None:
    register_response = client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )
    verification_code = register_response.json()["email_verification_code"]

    response = client.post(
        "/auth/verify-email",
        json={"email": " ADA@EXAMPLE.COM ", "code": verification_code},
    )

    assert response.status_code == 200
    assert response.json()["access_token"]
    assert "refresh_token" not in response.json()
    assert response.cookies.get(REFRESH_TOKEN_COOKIE_NAME)
    assert response.json()["email_verification_required"] is False
    assert response.json()["user"]["email_verified_at"] is not None
    assert session.query(AuditLog).filter_by(event_type="auth.email_verified").count() == 1


def test_verify_email_rejects_invalid_code(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )

    response = client.post(
        "/auth/verify-email",
        json={"email": "ada@example.com", "code": "000000"},
    )

    assert response.status_code == 400


def test_verify_email_persists_failed_attempts_before_returning_error(
    client: TestClient,
    session: Session,
) -> None:
    register_response = client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )
    verification_code = register_response.json()["email_verification_code"]

    for attempt in range(5):
        response = client.post(
            "/auth/verify-email",
            json={"email": "ada@example.com", "code": "000000"},
        )
        assert response.status_code == 400
        # Mirror the rollback a request-scoped session performs when a failed
        # request ends. The route must have committed the counted attempt first.
        session.rollback()
        stored_code = session.query(EmailVerificationCode).one()
        assert stored_code.attempt_count == attempt + 1

    assert stored_code.consumed_at is not None
    rejected_correct_code = client.post(
        "/auth/verify-email",
        json={"email": "ada@example.com", "code": verification_code},
    )

    assert rejected_correct_code.status_code == 400
    assert session.query(User).filter_by(email="ada@example.com").one().email_verified_at is None


def test_resend_email_verification_returns_fresh_local_code(client: TestClient) -> None:
    register_response = client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )

    response = client.post(
        "/auth/verify-email/resend",
        json={"email": "ada@example.com"},
    )

    assert response.status_code == 200
    assert response.json()["sent"] is True
    assert response.json()["email_verification_code"]
    assert response.json()["email_verification_code"] != register_response.json()[
        "email_verification_code"
    ]


def test_resend_email_verification_does_not_reveal_unknown_email(client: TestClient) -> None:
    response = client.post(
        "/auth/verify-email/resend",
        json={"email": "missing@example.com"},
    )

    assert response.status_code == 200
    assert response.json()["sent"] is True
    assert response.json()["email_verification_code"] is None


def test_login_rejects_invalid_password(client: TestClient) -> None:
    client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )

    response = client.post(
        "/auth/login",
        json={"email": "ada@example.com", "password": "wrong-password"},
    )

    assert response.status_code == 401


def test_login_rejects_unknown_email(client: TestClient) -> None:
    response = client.post(
        "/auth/login",
        json={"email": "missing@example.com", "password": "Whatever-password1!"},
    )

    assert response.status_code == 401


def test_login_locks_account_after_repeated_failures(
    client: TestClient,
    session: Session,
) -> None:
    client.post(
        "/auth/register",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )

    for _ in range(5):
        failed = client.post(
            "/auth/login",
            json={"email": "ada@example.com", "password": "wrong-password"},
        )
        assert failed.status_code == 401

    # The account is now locked: even the correct password is rejected, and no
    # successful login event is recorded.
    locked = client.post(
        "/auth/login",
        json={"email": "ada@example.com", "password": "Correct-password1!"},
    )

    assert locked.status_code == 401
    assert session.query(AuditLog).filter_by(event_type="auth.login_locked").count() >= 1
    assert session.query(AuditLog).filter_by(event_type="auth.login").count() == 0


def test_me_requires_verified_email_outside_local_env(
    client: TestClient,
    session: Session,
) -> None:
    production_settings = Settings(
        app_env="production",
        reload=False,
        enable_docs=False,
        frontend_base_url="https://app.example.com",
        database_url="postgresql+psycopg://postgres:postgres@db:5432/sql_assistant",
        jwt_secret_key="production-jwt-secret-with-at-least-32-bytes",
        fernet_key="production-fernet-secret-with-32-bytes",
        cors_allowed_origins=["https://app.example.com"],
        cors_allowed_origin_regex=None,
        email_from_address=None,
        smtp_host=None,
        smtp_username=None,
        smtp_password=None,
    )
    fastapi_app = cast(FastAPI, client.app)
    fastapi_app.dependency_overrides[get_settings] = lambda: production_settings
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    session.commit()
    token = create_access_token(str(user.id), production_settings)

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 403
    assert response.json()["detail"] == "Email verification is required."


def _register_and_login(client: TestClient, email: str = "ada@example.com") -> dict[str, str]:
    """Register a user and sign in, returning the login token pair."""

    client.post(
        "/auth/register",
        json={"email": email, "password": "Correct-password1!"},
    )
    login_response = client.post(
        "/auth/login",
        json={"email": email, "password": "Correct-password1!"},
    )
    return login_response.json()


def test_refresh_rotates_refresh_token_and_returns_new_token_pair(client: TestClient) -> None:
    _register_and_login(client)
    old_refresh_cookie = client.cookies.get(REFRESH_TOKEN_COOKIE_NAME)
    assert old_refresh_cookie

    # The refresh token cookie is sent automatically by the client.
    response = client.post("/auth/refresh")

    assert response.status_code == 200
    assert response.json()["access_token"]
    assert "refresh_token" not in response.json()
    new_refresh_cookie = client.cookies.get(REFRESH_TOKEN_COOKIE_NAME)
    assert new_refresh_cookie and new_refresh_cookie != old_refresh_cookie
    assert response.json()["user"]["email"] == "ada@example.com"

    # Reusing the rotated-out token is rejected.
    client.cookies.clear()
    client.cookies.set(REFRESH_TOKEN_COOKIE_NAME, old_refresh_cookie)
    reused_response = client.post("/auth/refresh")
    assert reused_response.status_code == 401


def test_refresh_rejects_missing_or_invalid_cookie(client: TestClient) -> None:
    missing_response = client.post("/auth/refresh")
    assert missing_response.status_code == 401


def test_refresh_rejects_untrusted_origin(client: TestClient) -> None:
    _register_and_login(client)
    response = client.post("/auth/refresh", headers={"Origin": "https://evil.test"})
    assert response.status_code == 403


def test_refresh_allows_trusted_origin(client: TestClient) -> None:
    _register_and_login(client)
    response = client.post("/auth/refresh", headers={"Origin": "http://localhost:5173"})
    assert response.status_code == 200


def test_logout_rejects_untrusted_origin(client: TestClient) -> None:
    _register_and_login(client)
    response = client.post("/auth/logout", headers={"Origin": "https://evil.test"})
    assert response.status_code == 403

    client.cookies.set(REFRESH_TOKEN_COOKIE_NAME, "x" * 40)
    invalid_response = client.post("/auth/refresh")
    assert invalid_response.status_code == 401


def test_logout_revokes_refresh_token(client: TestClient, session: Session) -> None:
    _register_and_login(client)

    response = client.post("/auth/logout")
    # The cookie is cleared and the token revoked, so a follow-up refresh fails.
    refresh_response = client.post("/auth/refresh")

    assert response.status_code == 200
    assert response.json()["revoked"] is True
    assert refresh_response.status_code == 401
    assert session.query(AuditLog).filter_by(event_type="auth.logout").count() == 1


def test_logout_returns_false_for_unknown_refresh_token(client: TestClient) -> None:
    client.cookies.set(REFRESH_TOKEN_COOKIE_NAME, "x" * 40)
    response = client.post("/auth/logout")

    assert response.status_code == 200
    assert response.json()["revoked"] is False


def test_me_returns_current_user_with_bearer_token(client: TestClient) -> None:
    token = _register_and_login(client)["access_token"]

    response = client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json()["email"] == "ada@example.com"


def test_me_rejects_missing_token(client: TestClient) -> None:
    response = client.get("/auth/me")

    assert response.status_code == 401
