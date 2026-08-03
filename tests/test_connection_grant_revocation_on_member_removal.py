from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.admin.membership_service import remove_workspace_membership
from sql_assistant.platform.metadata.database_connection_service import (
    create_database_connection,
    grant_connection_access,
    list_accessible_database_connections,
    set_connection_access_restricted,
    user_can_access_connection,
)
from sql_assistant.platform.models import (
    DatabaseConnection,
    DatabaseConnectionMemberAccess,
    DatabaseProviderType,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.workspace_member_service import remove_workspace_member


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(fernet_key="test-fernet-key")


def _add_member(session: Session, workspace: Workspace, user: User) -> WorkspaceMember:
    membership = WorkspaceMember(
        workspace_id=workspace.id,
        user_id=user.id,
        role=WorkspaceRole.MEMBER,
    )
    session.add(membership)
    session.flush()
    return membership


def _environment(
    session: Session, settings: Settings
) -> tuple[User, User, Workspace, DatabaseConnection, WorkspaceMember]:
    owner = create_user(session, email="owner@example.com", password="Correct-password1!")
    member = create_user(session, email="member@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")
    membership = _add_member(session, workspace, member)
    connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Payroll",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=":memory:",
    )
    set_connection_access_restricted(session, connection, access_restricted=True)
    grant_connection_access(
        session,
        workspace=workspace,
        connection=connection,
        member_user_id=member.id,
    )
    return owner, member, workspace, connection, membership


def _grant_count(session: Session, workspace: Workspace, member: User) -> int:
    return len(
        session.scalars(
            select(DatabaseConnectionMemberAccess).where(
                DatabaseConnectionMemberAccess.workspace_id == workspace.id,
                DatabaseConnectionMemberAccess.user_id == member.id,
            )
        ).all()
    )


def test_removing_a_member_then_re_adding_does_not_restore_connection_access(
    session: Session, settings: Settings
) -> None:
    owner, member, workspace, connection, membership = _environment(session, settings)

    # The grant works while the membership exists.
    assert user_can_access_connection(
        session, user=member, workspace=workspace, connection=connection
    )

    remove_workspace_member(
        session,
        actor=owner,
        workspace=workspace,
        membership_id=membership.id,
    )
    assert _grant_count(session, workspace, member) == 0

    # Re-invite the same user: access must NOT come back on its own.
    _add_member(session, workspace, member)

    assert not user_can_access_connection(
        session, user=member, workspace=workspace, connection=connection
    )
    assert list_accessible_database_connections(session, user=member, workspace=workspace) == []

    # Only an explicit regrant restores it.
    grant_connection_access(
        session,
        workspace=workspace,
        connection=connection,
        member_user_id=member.id,
    )

    assert user_can_access_connection(
        session, user=member, workspace=workspace, connection=connection
    )


def test_platform_admin_removal_also_revokes_connection_grants(
    session: Session, settings: Settings
) -> None:
    _owner, member, workspace, connection, _membership = _environment(session, settings)

    remove_workspace_membership(session, workspace_id=workspace.id, user_id=member.id)
    assert _grant_count(session, workspace, member) == 0

    _add_member(session, workspace, member)

    assert not user_can_access_connection(
        session, user=member, workspace=workspace, connection=connection
    )


def test_removal_leaves_other_members_grants_intact(
    session: Session, settings: Settings
) -> None:
    owner, member, workspace, connection, membership = _environment(session, settings)
    other = create_user(session, email="other@example.com", password="Correct-password1!")
    _add_member(session, workspace, other)
    grant_connection_access(
        session,
        workspace=workspace,
        connection=connection,
        member_user_id=other.id,
    )

    remove_workspace_member(
        session,
        actor=owner,
        workspace=workspace,
        membership_id=membership.id,
    )

    assert _grant_count(session, workspace, other) == 1
    assert user_can_access_connection(
        session, user=other, workspace=workspace, connection=connection
    )
