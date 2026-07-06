from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.models import ChatMessageRole
from sql_assistant.platform.workspace.chat_message_service import (
    create_chat_message,
    delete_chat_messages,
    list_chat_messages,
    normalize_chat_message_content,
)
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.session_service import create_chat_session


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_normalize_chat_message_content_strips_outer_whitespace() -> None:
    assert (
        normalize_chat_message_content("  Show revenue by country  ")
        == "Show revenue by country"
    )


def test_create_chat_message_scopes_to_user_workspace_and_session(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user=user, workspace=workspace, title="Revenue")

    message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "  Show revenue by country  ",
        metadata={"source": "test"},
    )

    assert message.user == user
    assert message.workspace == workspace
    assert message.chat_session == chat_session
    assert message.role == ChatMessageRole.USER
    assert message.content == "Show revenue by country"
    assert message.metadata_json == {"source": "test"}


def test_create_chat_message_supports_assistant_role_for_backend_pipeline(
    session: Session,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user=user, workspace=workspace, title="Revenue")

    message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "The top country is Germany.",
        role=ChatMessageRole.ASSISTANT,
    )

    assert message.role == ChatMessageRole.ASSISTANT


def test_create_chat_message_rejects_session_outside_user_workspace(session: Session) -> None:
    first_user = create_user(session, email="ada@example.com", password="Correct-password1!")
    second_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    first_workspace = create_workspace(session, owner=first_user, name="Ada Analytics")
    second_workspace = create_workspace(session, owner=second_user, name="Grace Analytics")
    other_chat_session = create_chat_session(
        session,
        user=second_user,
        workspace=second_workspace,
        title="Other",
    )

    with pytest.raises(ValueError):
        create_chat_message(
            session,
            first_user,
            first_workspace,
            other_chat_session,
            "Show revenue",
        )


def test_list_chat_messages_returns_user_session_messages_in_creation_order(
    session: Session,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=other_user, name="Grace Analytics")
    chat_session = create_chat_session(session, user=user, workspace=workspace, title="Revenue")
    other_chat_session = create_chat_session(
        session,
        user=other_user,
        workspace=other_workspace,
        title="Other",
    )
    first_message = create_chat_message(session, user, workspace, chat_session, "First")
    second_message = create_chat_message(session, user, workspace, chat_session, "Second")
    create_chat_message(session, other_user, other_workspace, other_chat_session, "Other")

    messages = list_chat_messages(session, user, workspace, chat_session)

    assert messages == [first_message, second_message]


def test_delete_chat_messages_removes_user_session_messages(session: Session) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=other_user, name="Grace Analytics")
    chat_session = create_chat_session(session, user=user, workspace=workspace, title="Revenue")
    other_chat_session = create_chat_session(
        session,
        user=other_user,
        workspace=other_workspace,
        title="Other",
    )
    create_chat_message(session, user, workspace, chat_session, "First")
    create_chat_message(session, user, workspace, chat_session, "Second")
    other_message = create_chat_message(
        session,
        other_user,
        other_workspace,
        other_chat_session,
        "Other",
    )

    deleted_count = delete_chat_messages(session, user, workspace, chat_session)

    assert deleted_count == 2
    assert list_chat_messages(session, user, workspace, chat_session) == []
    assert list_chat_messages(session, other_user, other_workspace, other_chat_session) == [
        other_message
    ]
