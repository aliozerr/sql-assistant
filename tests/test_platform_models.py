from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.db.base import Base
from sql_assistant.platform.models import (
    PlatformRole,
    QueryMemoryCandidateStatus,
    QueryMemoryEmbeddingStatus,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
    enum_values,
)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_user_workspace_membership_defaults(session: Session) -> None:
    user = User(email="ada@example.com", hashed_password="hashed")
    workspace = Workspace(name="Ada Team", slug="ada-team")
    membership = WorkspaceMember(user=user, workspace=workspace)

    session.add(membership)
    session.commit()
    session.refresh(user)
    session.refresh(workspace)

    assert user.platform_role == PlatformRole.USER
    assert user.is_active is True
    assert workspace.members[0].role == WorkspaceRole.MEMBER
    assert workspace.members[0].user.email == "ada@example.com"
    assert user.memberships[0].workspace.slug == "ada-team"


def test_enum_values_use_public_role_values() -> None:
    assert enum_values(PlatformRole) == ["admin", "platform_auditor", "user"]
    assert enum_values(WorkspaceRole) == ["owner", "admin", "member"]
    assert enum_values(QueryMemoryCandidateStatus) == ["candidate", "approved", "rejected"]
    assert enum_values(QueryMemoryEmbeddingStatus) == ["pending", "embedded", "failed"]


def test_user_email_must_be_unique(session: Session) -> None:
    session.add_all(
        [
            User(email="same@example.com", hashed_password="first"),
            User(email="same@example.com", hashed_password="second"),
        ]
    )

    with pytest.raises(IntegrityError):
        session.commit()


def test_workspace_membership_must_be_unique_per_user(session: Session) -> None:
    user = User(email="grace@example.com", hashed_password="hashed")
    workspace = Workspace(name="Grace Team", slug="grace-team")
    session.add_all(
        [
            WorkspaceMember(user=user, workspace=workspace, role=WorkspaceRole.OWNER),
            WorkspaceMember(user=user, workspace=workspace, role=WorkspaceRole.ADMIN),
        ]
    )

    with pytest.raises(IntegrityError):
        session.commit()
