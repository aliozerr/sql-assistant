from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.chat_message_service import create_chat_message
from sql_assistant.platform.conversation_context_service import (
    build_recent_conversation_context,
    serialize_conversation_context,
)
from sql_assistant.platform.models import ChatMessageRole
from sql_assistant.platform.service import create_workspace
from sql_assistant.platform.session_service import create_chat_session


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_build_recent_conversation_context_keeps_bounded_messages(
    session: Session,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    messages = [
        create_chat_message(session, user, workspace, chat_session, f"message {index}")
        for index in range(5)
    ]

    context = build_recent_conversation_context(messages, max_messages=2)

    assert [item["content"] for item in context] == ["message 3", "message 4"]


def test_build_recent_conversation_context_summarizes_sql_without_rows(
    session: Session,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "TR has 120 revenue.",
        role=ChatMessageRole.ASSISTANT,
        metadata={
            "sql_generation": {
                "sql_hash": "sql-hash-123",
                "explanation": "Lists revenue by country.",
            },
            "sql_execution": {
                "columns": ["country", "revenue"],
                "rows": [{"country": "TR", "revenue": 120}],
                "row_count": 1,
            },
        },
    )

    context = build_recent_conversation_context([message])

    assert context == [
        {
            "role": "assistant",
            "content": "TR has 120 revenue.",
            "sql_summary": {
                "sql_hash": "sql-hash-123",
                "explanation": "Lists revenue by country.",
                "columns": ["country", "revenue"],
                "row_count": 1,
            },
        }
    ]
    assert "rows" not in serialize_conversation_context(context)


def test_build_recent_conversation_context_truncates_large_text_fields(
    session: Session,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "x" * 700,
        role=ChatMessageRole.ASSISTANT,
        metadata={
            "sql_generation": {
                "sql_hash": "sql-hash-123",
                "explanation": "y" * 400,
            },
            "sql_execution": {
                "columns": ["country", "revenue"],
                "row_count": 1,
            },
        },
    )

    context = build_recent_conversation_context([message])

    assert context[0]["content"] == f"{'x' * 497}..."
    sql_summary = context[0]["sql_summary"]
    assert isinstance(sql_summary, dict)
    assert sql_summary["explanation"] == f"{'y' * 237}..."


def test_serialize_conversation_context_returns_none_for_empty_context() -> None:
    assert serialize_conversation_context([]) == "none"
