from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.service import create_workspace
from sql_assistant.platform.session_service import (
    WorkspaceAccessError,
    create_chat_session,
    get_chat_session,
    list_chat_sessions,
    normalize_chat_session_title,
    user_has_workspace_access,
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
    user = create_user(session, email="ada@example.com", password="correct-password")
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
    owner = create_user(session, email="ada@example.com", password="correct-password")
    outsider = create_user(session, email="grace@example.com", password="correct-password")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    with pytest.raises(WorkspaceAccessError):
        create_chat_session(session, user=outsider, workspace=workspace)


def test_user_has_workspace_access_reflects_membership(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="correct-password")
    outsider = create_user(session, email="grace@example.com", password="correct-password")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")

    assert user_has_workspace_access(session, owner, workspace) is True
    assert user_has_workspace_access(session, outsider, workspace) is False


def test_list_chat_sessions_returns_only_user_workspace_sessions(session: Session) -> None:
    owner = create_user(session, email="ada@example.com", password="correct-password")
    other_user = create_user(session, email="grace@example.com", password="correct-password")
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
    owner = create_user(session, email="ada@example.com", password="correct-password")
    other_user = create_user(session, email="grace@example.com", password="correct-password")
    workspace = create_workspace(session, owner=owner, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=other_user, name="Grace Analytics")
    chat_session = create_chat_session(session, user=owner, workspace=workspace)
    other_chat_session = create_chat_session(session, user=other_user, workspace=other_workspace)

    assert get_chat_session(session, owner, workspace, chat_session.id) == chat_session
    assert get_chat_session(session, owner, workspace, other_chat_session.id) is None
