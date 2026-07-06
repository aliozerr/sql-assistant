from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.models import WorkspaceMember, WorkspaceRole
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    create_chat_session,
    get_chat_session,
    get_workspace_membership,
    list_chat_sessions,
    normalize_chat_session_title,
    require_workspace_access,
    require_workspace_role,
    user_has_workspace_access,
    user_has_workspace_role,
)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_normalize_chat_session_title_uses_default_for_blank_title() -> None:
    assert normalize_chat_session_title("  Revenue   analysis ") == "Revenue analysis"
    assert normalize_chat_session_title("   ") == "New chat"
    assert normalize_chat_session_title(None) == "New chat"


def test_create_chat_session_scopes_to_user_and_workspace(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    chat_session = create_chat_session(
        session,
        user=user,
        workspace=workspace,
        title=" Revenue analysis ",
    )

    assert chat_session.user == user
    assert chat_session.workspace == workspace
    assert chat_session.title == "Revenue analysis"


def test_create_chat_session_rejects_non_member(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    outsider = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    with pytest.raises(WorkspaceAccessError):
        create_chat_session(session, user=outsider, workspace=workspace)


def test_user_has_workspace_access_reflects_membership(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    outsider = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    assert user_has_workspace_access(session, owner, workspace) is True
    assert user_has_workspace_access(session, outsider, workspace) is False


def test_get_workspace_membership_returns_membership_for_member(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    membership = get_workspace_membership(session, owner, workspace)

    assert membership is not None
    assert membership.user == owner
    assert membership.workspace == workspace


def test_require_workspace_access_returns_membership_for_member(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    membership = require_workspace_access(session, owner, workspace)

    assert membership.user == owner


def test_require_workspace_access_rejects_non_member(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    outsider = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    with pytest.raises(WorkspaceAccessError):
        require_workspace_access(session, outsider, workspace)


def test_user_has_workspace_role_uses_role_hierarchy(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    assert user_has_workspace_role(session, owner, workspace, WorkspaceRole.MEMBER) is True
    assert user_has_workspace_role(session, owner, workspace, WorkspaceRole.ADMIN) is True
    assert user_has_workspace_role(session, owner, workspace, WorkspaceRole.OWNER) is True


def test_require_workspace_role_rejects_insufficient_role(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    member = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")
    session.add(WorkspaceMember(user=member, workspace=workspace, role=WorkspaceRole.MEMBER))
    session.flush()

    with pytest.raises(WorkspaceRoleError):
        require_workspace_role(session, member, workspace, WorkspaceRole.ADMIN)


def test_require_workspace_role_returns_membership_for_sufficient_role(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    membership = require_workspace_role(session, owner, workspace, WorkspaceRole.ADMIN)

    assert membership.user == owner


def test_list_chat_sessions_returns_only_user_workspace_sessions(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    first_workspace = create_workspace(session, owner=owner, name="First Team")
    second_workspace = create_workspace(session, owner=owner, name="Second Team")
    other_workspace = create_workspace(session, owner=other_user, name="Other Team")
    first_session = create_chat_session(session, user=owner, workspace=first_workspace, title="One")
    second_session = create_chat_session(
        session,
        user=owner,
        workspace=first_workspace,
        title="Two",
    )
    create_chat_session(session, user=owner, workspace=second_workspace, title="Three")
    create_chat_session(session, user=other_user, workspace=other_workspace, title="Four")

    chat_sessions = list_chat_sessions(session, owner, first_workspace)

    assert chat_sessions == [second_session, first_session]


def test_get_chat_session_returns_only_owned_workspace_session(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=other_user, name="Grace Analytics")
    chat_session = create_chat_session(session, user=owner, workspace=workspace)
    other_chat_session = create_chat_session(session, user=other_user, workspace=other_workspace)

    assert get_chat_session(session, owner, workspace, chat_session.id) == chat_session
    assert get_chat_session(session, owner, workspace, other_chat_session.id) is None
