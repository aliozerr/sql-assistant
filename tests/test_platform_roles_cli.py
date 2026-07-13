from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.maintenance.platform_roles import (
    PlatformRoleGrantError,
    set_platform_role_by_email,
)
from sql_assistant.platform.models import AuditLog, PlatformRole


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


def _make_user(session: Session, email: str) -> None:
    create_user(session, email=email, password="Correct-password1!")
    session.commit()


def test_cli_grants_admin_and_audits(session: Session) -> None:
    _make_user(session, "founder@example.com")

    result = set_platform_role_by_email(
        session, email="founder@example.com", role=PlatformRole.ADMIN
    )

    assert result.previous_role == PlatformRole.USER
    assert result.new_role == PlatformRole.ADMIN
    assert result.email == "founder@example.com"

    audit = session.scalars(
        select(AuditLog).where(AuditLog.event_type == "platform_admin.role_changed")
    ).one()
    assert audit.user_id == result.user_id
    assert audit.metadata_json["previous_role"] == "user"
    assert audit.metadata_json["new_role"] == "admin"
    assert audit.metadata_json["target_user_id"] == str(result.user_id)


def test_cli_grants_auditor(session: Session) -> None:
    _make_user(session, "reviewer@example.com")

    result = set_platform_role_by_email(
        session, email="reviewer@example.com", role=PlatformRole.PLATFORM_AUDITOR
    )
    assert result.new_role == PlatformRole.PLATFORM_AUDITOR


def test_cli_revokes_by_setting_user_role(session: Session) -> None:
    _make_user(session, "expet@example.com")
    set_platform_role_by_email(session, email="expet@example.com", role=PlatformRole.ADMIN)

    result = set_platform_role_by_email(
        session, email="expet@example.com", role=PlatformRole.USER
    )
    assert result.previous_role == PlatformRole.ADMIN
    assert result.new_role == PlatformRole.USER


def test_cli_unknown_email_raises(session: Session) -> None:
    with pytest.raises(PlatformRoleGrantError):
        set_platform_role_by_email(session, email="ghost@example.com", role=PlatformRole.ADMIN)


def test_cli_email_is_normalized(session: Session) -> None:
    _make_user(session, "casey@example.com")

    result = set_platform_role_by_email(
        session, email="  CASEY@EXAMPLE.COM ", role=PlatformRole.PLATFORM_AUDITOR
    )
    assert result.email == "casey@example.com"
    assert result.new_role == PlatformRole.PLATFORM_AUDITOR
