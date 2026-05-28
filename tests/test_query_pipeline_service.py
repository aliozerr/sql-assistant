from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.llm.providers import LLMChatRequest, LLMChatResult
from sql_assistant.platform.database_connection_service import create_database_connection
from sql_assistant.platform.llm_provider_service import create_llm_provider_connection
from sql_assistant.platform.models import (
    DatabaseProviderType,
    LLMProviderConnection,
    LLMProviderType,
)
from sql_assistant.platform.query_execution_service import (
    ReadOnlyQueryExecutionError,
    execute_readonly_query,
)
from sql_assistant.platform.query_pipeline_service import (
    parse_sql_generation_response,
    run_sql_pipeline_skeleton,
)
from sql_assistant.platform.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_run_sql_pipeline_skeleton_generates_and_validates_sql(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY,
                    country TEXT NOT NULL,
                    revenue NUMERIC NOT NULL
                )
                """
            )
        )
        connection.execute(
            text("INSERT INTO orders (country, revenue) VALUES ('TR', 120), ('US', 80)")
        )

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    llm_connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="sk-test-secret",
        default_model="gpt-test",
    )
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )
    seen_request: dict[str, object] = {}

    def fake_send_chat(
        connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_request["connection_id"] = str(connection.id)
        seen_request["request"] = request
        return LLMChatResult(
            content=(
                '{"sql":"SELECT country, SUM(revenue) AS total_revenue FROM orders '
                'GROUP BY country","confidence":0.91,"explanation":"Groups revenue by country."}'
            )
        )

    result = run_sql_pipeline_skeleton(
        question="Show revenue by country",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        send_llm_chat=fake_send_chat,
    )

    request = seen_request["request"]
    assert isinstance(request, LLMChatRequest)
    assert seen_request["connection_id"] == str(llm_connection.id)
    assert "orders" in request.messages[1].content
    assert result.assistant_content == "Groups revenue by country."
    assert result.metadata["query_pipeline_status"] == "executed"
    assert result.metadata["sql_execution_status"] == "succeeded"
    assert result.metadata["sql_validation"] == {"is_valid": True, "errors": []}
    execution_metadata = result.metadata["sql_execution"]
    assert isinstance(execution_metadata, dict)
    assert execution_metadata["columns"] == ["country", "total_revenue"]
    assert execution_metadata["rows"] == [
        {"country": "TR", "total_revenue": 120},
        {"country": "US", "total_revenue": 80},
    ]
    assert execution_metadata["row_count"] == 2
    assert execution_metadata["row_limit"] == 100
    assert isinstance(execution_metadata["duration_ms"], int)


def test_run_sql_pipeline_skeleton_reports_validation_failure(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY)"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    llm_connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="sk-test-secret",
        default_model="gpt-test",
    )
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )

    result = run_sql_pipeline_skeleton(
        question="Delete old orders",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        send_llm_chat=lambda *_args: LLMChatResult(
            content='{"sql":"DELETE FROM orders","confidence":0.4,"explanation":"Deletes orders."}'
        ),
    )

    assert result.metadata["query_pipeline_status"] == "validation_failed"
    assert result.metadata["sql_execution_status"] == "not_started"
    assert result.metadata["sql_validation"] == {
        "is_valid": False,
        "errors": ["Only read-only SELECT-style queries are allowed."],
    }


def test_parse_sql_generation_response_accepts_json_fence() -> None:
    draft = parse_sql_generation_response(
        """
        ```json
        {"sql": null, "confidence": 0.2, "explanation": "Missing customer table."}
        ```
        """
    )

    assert draft.sql is None
    assert draft.confidence == 0.2
    assert draft.explanation == "Missing customer table."


def test_execute_readonly_query_returns_bounded_rows(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(
            text("INSERT INTO orders (country) VALUES ('TR'), ('US'), ('DE')")
        )

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )

    result = execute_readonly_query(
        database_connection,
        settings,
        "SELECT id, country FROM orders ORDER BY id",
        dialect="sqlite",
        row_limit=2,
        timeout_seconds=5,
    )

    assert result.columns == ["id", "country"]
    assert result.rows == [{"id": 1, "country": "TR"}, {"id": 2, "country": "US"}]
    assert result.row_count == 2
    assert result.row_limit == 2


def test_execute_readonly_query_rejects_invalid_sql(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "target.db"
    target_database_path.touch()
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )

    with pytest.raises(ReadOnlyQueryExecutionError, match="SQL validation failed"):
        execute_readonly_query(
            database_connection,
            settings,
            "DELETE FROM orders",
            dialect="sqlite",
        )
