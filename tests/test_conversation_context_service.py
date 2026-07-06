from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.platform.models import ChatMessageRole
from sql_assistant.platform.query.conversation_context_service import (
    build_recent_conversation_context,
    serialize_conversation_context,
)
from sql_assistant.platform.workspace.chat_message_service import create_chat_message
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.session_service import create_chat_session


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


def test_build_recent_conversation_context_includes_clarification_pair(
    session: Session,
) -> None:
    # The follow-up turn only benefits from the user's answer if the clarifying
    # question and the answer both survive into the recent-conversation context.
    user = create_user(session, email="clar@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Clarify Analytics")
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    create_chat_message(session, user, workspace, chat_session, "son ayki satışlar")
    clarification = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Which date column should I use — order_date or ship_date?",
        role=ChatMessageRole.ASSISTANT,
        metadata={
            "query_pipeline_status": "needs_clarification",
            "clarification": {
                "question": "Which date column should I use — order_date or ship_date?",
                "reason": "orders has both order_date and ship_date.",
            },
        },
    )
    answer = create_chat_message(session, user, workspace, chat_session, "order_date")

    context = build_recent_conversation_context([clarification, answer])
    serialized = serialize_conversation_context(context)

    assert context[0]["role"] == "assistant"
    assert context[0]["content"] == "Which date column should I use — order_date or ship_date?"
    # The clarification carries no SQL, so no SQL summary is attached.
    assert "sql_summary" not in context[0]
    assert context[1] == {"role": "user", "content": "order_date"}
    assert "order_date" in serialized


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
