from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

import sql_assistant.platform.query.answer_synthesis_service as answer_synthesis_service
import sql_assistant.platform.query.query_pipeline_service as query_pipeline_service
import sql_assistant.platform.query.query_schema_context_service as query_schema_context_service
from sql_assistant.api.routes.chat_messages import build_public_chat_query_metadata
from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.llm.client import LLMClientError
from sql_assistant.llm.providers import LLMChatRequest, LLMChatResult, LLMUsageMetadata
from sql_assistant.platform.memory.embedding_service import create_fake_embedding
from sql_assistant.platform.memory.query_memory_embedding_service import (
    ensure_query_memory_embedding,
)
from sql_assistant.platform.memory.query_memory_service import (
    maybe_create_query_memory_candidate,
    update_query_memory_candidate_review,
)
from sql_assistant.platform.metadata.database_connection_service import create_database_connection
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseForeignKeyMetadata,
    DatabaseRoutineMetadata,
    DatabaseRoutineParameterMetadata,
    DatabaseRoutinesMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.metadata.llm_provider_service import create_llm_provider_connection
from sql_assistant.platform.metadata.routine_snapshot_service import (
    create_database_routine_snapshot,
)
from sql_assistant.platform.metadata.schema_snapshot_service import create_database_schema_snapshot
from sql_assistant.platform.models import (
    ChatMessageRole,
    DataAccessPolicyRule,
    DataAccessPolicyRuleType,
    DatabaseConnection,
    DatabaseProviderType,
    LLMProviderConnection,
    LLMProviderType,
    QueryMemoryCandidateStatus,
    ResponseLanguage,
    UsageEventStatus,
    UsageOperationType,
    WorkspaceMember,
    WorkspaceRole,
)
from sql_assistant.platform.observability.usage_event_service import list_usage_events_for_workspace
from sql_assistant.platform.query.followup_suggestion_service import (
    FOLLOWUP_SUGGESTION_SYSTEM_PROMPT,
)
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    _configure_readonly_session,
    _is_statement_timeout_enforced,
    execute_readonly_query,
)
from sql_assistant.platform.query.query_pipeline_service import (
    parse_sql_generation_response,
    render_answer_synthesis_prompt,
    run_sql_pipeline_skeleton,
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


@pytest.fixture(autouse=True)
def disable_visualization_planner_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep query pipeline tests isolated from local optional-stage env flags."""

    monkeypatch.setenv("VISUALIZATION_PLANNER_ENABLED", "false")
    monkeypatch.setenv("VISUALIZATION_PLANNER_LLM_ENABLED", "false")
    monkeypatch.setenv("VISUALIZATION_PLANNER_MAX_RESULT_ROWS", "5")
    monkeypatch.setenv("VISUALIZATION_PLANNER_MAX_TOKENS", "300")
    monkeypatch.setenv("VISUALIZATION_PLANNER_TIMEOUT_SECONDS", "5")
    monkeypatch.setenv("FOLLOWUP_SUGGESTIONS_LLM_ENABLED", "false")


def test_run_sql_pipeline_skeleton_generates_and_validates_sql(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        visualization_planner_enabled=False,
        answer_synthesis_llm_enabled=True,
    )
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
    workspace.llm_result_sharing_enabled = True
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
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        assert str(connection.id) == str(llm_connection.id)
        seen_requests.append(request)
        if len(seen_requests) == 2:
            return LLMChatResult(content="TR has 120 total revenue and US has 80 total revenue.")
        return LLMChatResult(
            content=(
                '{"sql":"SELECT country, revenue AS total_revenue FROM orders '
                'ORDER BY country DESC","confidence":0.91,'
                '"explanation":"Lists revenue by country."}'
            )
        )

    result = run_sql_pipeline_skeleton(
        question="Show revenue by country",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        send_llm_chat=fake_send_chat,
    )

    sql_generation_request = seen_requests[0]
    answer_synthesis_request = seen_requests[1]
    assert "orders" in sql_generation_request.messages[1].content
    assert "TR" in answer_synthesis_request.messages[1].content
    assert "total_revenue" in answer_synthesis_request.messages[1].content
    assert result.assistant_content == "TR has 120 total revenue and US has 80 total revenue."
    assert result.metadata["query_pipeline_status"] == "answered"
    assert isinstance(result.metadata["schema_hash"], str)
    assert result.metadata["sql_execution_status"] == "succeeded"
    assert result.metadata["answer_synthesis_status"] == "succeeded"
    assert result.metadata["sql_validation"] == {"is_valid": True, "errors": []}
    assert result.metadata["query_safety"] == {
        "status": "passed",
        "checks": {
            "validation_passed": True,
            "schema_references_known": True,
            "dialect_available": True,
        },
        "warnings": [],
    }
    assert result.metadata["quality_judge"] == {
        "status": "passed",
        "mode": "deterministic",
        "question_sql_alignment": "passed",
        "result_answer_alignment": "passed",
        "memory_usage_alignment": "not_run",
        "score": 1.0,
        "warnings": [],
        "error_code": None,
    }
    assert result.metadata["llm_judge"] == {
        "status": "not_run",
        "score": 0.0,
        "question_sql_alignment": "not_applicable",
        "result_answer_alignment": "not_applicable",
        "memory_usage_alignment": "not_applicable",
        "issues": [],
        "summary": "LLM judge is disabled.",
        "recommended_action": "needs_review",
    }
    assert result.metadata["visualization"] == {
        "status": "table_only",
        "chart_type": "table",
        "confidence": 0.0,
        "title": "Result table",
        "reason": "Visualization planner fell back to a table.",
        "encoding": {},
        "sort": None,
        "limits": {},
        "validation_warnings": ["Visualization planner is disabled."],
        "fallback_reason": "Visualization planner is disabled.",
        "selection_source": "fallback",
        "selection_reason": "Visualization planner is disabled.",
        "provider_error_code": None,
        "response_format": None,
    }
    execution_metadata = result.metadata["sql_execution"]
    assert isinstance(execution_metadata, dict)
    assert execution_metadata["columns"] == ["country", "total_revenue"]
    assert execution_metadata["rows"] == [
        {"country": "US", "total_revenue": 80},
        {"country": "TR", "total_revenue": 120},
    ]
    assert execution_metadata["row_count"] == 2
    assert execution_metadata["row_limit"] == 20
    assert execution_metadata["row_limit_source"] == "default"
    assert execution_metadata["requested_row_limit"] is None
    assert isinstance(execution_metadata["duration_ms"], int)
    assert execution_metadata["timeout_seconds"] == 15
    assert execution_metadata["timeout_enforced"] is False


def test_run_sql_pipeline_skeleton_answers_deterministically_without_second_llm_call(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", visualization_planner_enabled=False)
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT NOT NULL)")
        )
        connection.execute(
            text("INSERT INTO orders (country) VALUES ('TR'), ('US')")
        )

    user = create_user(session, email="det@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Det Analytics")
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
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=(
                '{"sql":"SELECT country FROM orders ORDER BY country",'
                '"confidence":0.9,"explanation":"Lists countries by name."}'
            )
        )

    result = run_sql_pipeline_skeleton(
        question="List countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=create_chat_session(
            session, workspace=workspace, user=user, title="Det"
        ),
        send_llm_chat=fake_send_chat,
    )

    # Only the SQL-generation call is made; the answer is rendered
    # deterministically from the actual result values (not the explanation).
    assert len(seen_requests) == 1
    assert result.metadata["answer_synthesis_status"] == "deterministic"
    assert result.assistant_content == "Found 2 results: (country: TR); (country: US)."
    assert result.metadata["query_pipeline_status"] == "answered"


def test_run_sql_pipeline_skeleton_grants_local_providers_a_larger_llm_timeout(
    tmp_path: Path,
    session: Session,
) -> None:
    """`local` providers get the generous local budget; cloud stays cloud-tuned.

    Regression guard for the reported divergence: local model servers generate
    far slower than the cloud-tuned ``sql_generation_timeout_seconds`` (40s), so
    the SQL-generation call must receive the larger ``local_llm_timeout_seconds``
    budget rather than the cloud cap that made chat time out.
    """

    settings = Settings(fernet_key="test-fernet-key", visualization_planner_enabled=False)
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT NOT NULL)")
        )
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR'), ('US')"))

    user = create_user(session, email="timeout@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Timeout Analytics")
    database_connection = create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )
    local_connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Local LM Studio",
        provider_type=LLMProviderType.LOCAL,
        base_url="http://127.0.0.1:1234/v1",
        default_model="local-model",
    )
    cloud_connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="sk-test-secret",
        default_model="gpt-test",
    )

    def run_and_capture(llm_connection: LLMProviderConnection) -> float:
        captured: list[float | None] = []

        def fake_send_chat(
            _connection: LLMProviderConnection,
            _settings: Settings,
            request: LLMChatRequest,
        ) -> LLMChatResult:
            captured.append(request.timeout_seconds)
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders ORDER BY country",'
                    '"confidence":0.9,"explanation":"Lists countries."}'
                )
            )

        run_sql_pipeline_skeleton(
            question="List countries",
            llm_connection=llm_connection,
            database_connection=database_connection,
            settings=settings,
            send_llm_chat=fake_send_chat,
        )
        assert captured and captured[0] is not None
        return captured[0]

    local_timeout = run_and_capture(local_connection)
    cloud_timeout = run_and_capture(cloud_connection)

    # Cloud stays capped at the cloud-tuned stage budget; local is granted the
    # far larger local budget, which exceeds the entire cloud pipeline budget.
    assert cloud_timeout <= settings.sql_generation_timeout_seconds
    assert local_timeout > settings.query_pipeline_timeout_seconds
    assert local_timeout <= settings.local_llm_timeout_seconds


def _build_clarification_pipeline_env(
    session: Session,
    tmp_path: Path,
    settings: Settings,
    *,
    email: str,
) -> tuple[object, object, LLMProviderConnection, object, object]:
    """Create user/workspace/LLM/DB/chat-session context for clarification tests."""

    target_database_path = tmp_path / "clarification.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY,
                    order_date TEXT NOT NULL,
                    ship_date TEXT NOT NULL,
                    revenue NUMERIC NOT NULL
                )
                """
            )
        )
        connection.execute(
            text(
                "INSERT INTO orders (order_date, ship_date, revenue) "
                "VALUES ('2026-06-01', '2026-06-03', 120)"
            )
        )
    user = create_user(session, email=email, password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Clarify Analytics")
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
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Clarify")
    return user, workspace, llm_connection, database_connection, chat_session


def test_run_sql_pipeline_skeleton_short_circuits_on_clarification(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", visualization_planner_enabled=False)
    user, workspace, llm_connection, database_connection, chat_session = (
        _build_clarification_pipeline_env(session, tmp_path, settings, email="clar1@example.com")
    )
    clarifying_question = "Which date column should I use — order_date or ship_date?"
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=json.dumps(
                {
                    "needs_clarification": True,
                    "question": clarifying_question,
                    "reason": "orders has both order_date and ship_date.",
                }
            )
        )

    result = run_sql_pipeline_skeleton(
        question="son ayki satışlar",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        conversation_messages=[],
        send_llm_chat=fake_send_chat,
    )

    # The generation prompt offered the clarification option, and exactly one LLM
    # call was made: no answer synthesis, and no SQL was ever executed.
    assert len(seen_requests) == 1
    assert "needs_clarification" in seen_requests[0].messages[1].content
    assert result.assistant_content == clarifying_question
    assert result.metadata["query_pipeline_status"] == "needs_clarification"
    assert result.metadata["clarification"] == {
        "question": clarifying_question,
        "reason": "orders has both order_date and ship_date.",
    }
    assert result.metadata["sql_execution_status"] == "not_started"
    assert "sql_execution" not in result.metadata
    assert "sql_generation" not in result.metadata
    assert "visualization" not in result.metadata

    # The generation call succeeded, so it is recorded as a successful usage event.
    usage_events = list_usage_events_for_workspace(session, workspace)
    sql_generation_events = [
        event
        for event in usage_events
        if event.operation_type == UsageOperationType.SQL_GENERATION
    ]
    assert len(sql_generation_events) == 1
    assert sql_generation_events[0].status == UsageEventStatus.SUCCEEDED

    # A clarification turn must never seed a query-memory candidate.
    user_message = create_chat_message(
        session, user, workspace, chat_session, "son ayki satışlar"
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        result.assistant_content,
        role=ChatMessageRole.ASSISTANT,
        metadata=result.metadata,
    )
    candidate = maybe_create_query_memory_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        user_message=user_message,
        assistant_message=assistant_message,
        pipeline_metadata=result.metadata,
    )
    assert candidate is None


def test_run_sql_pipeline_skeleton_one_round_guard_forbids_second_clarification(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", visualization_planner_enabled=False)
    user, workspace, llm_connection, database_connection, chat_session = (
        _build_clarification_pipeline_env(session, tmp_path, settings, email="clar2@example.com")
    )
    # The immediately preceding assistant turn already asked for clarification.
    prior_user_message = create_chat_message(
        session, user, workspace, chat_session, "son ayki satışlar"
    )
    prior_clarification = create_chat_message(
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
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        # Even though the model tries to clarify again, the guard must not honor it.
        return LLMChatResult(
            content=json.dumps(
                {"needs_clarification": True, "question": "Which one exactly?"}
            )
        )

    result = run_sql_pipeline_skeleton(
        question="order_date",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        conversation_messages=[prior_user_message, prior_clarification],
        send_llm_chat=fake_send_chat,
    )

    generation_prompt = seen_requests[0].messages[1].content
    # The prompt tells the generator clarification is off and demands best-effort SQL.
    assert "Clarification is not available" in generation_prompt
    assert "needs_clarification" not in generation_prompt
    # A repeated clarification is not honored: no second clarification is surfaced.
    assert result.metadata["query_pipeline_status"] != "needs_clarification"
    assert "clarification" not in result.metadata


def test_run_sql_pipeline_skeleton_omits_clarification_option_when_disabled(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        visualization_planner_enabled=False,
        clarification_enabled=False,
    )
    user, workspace, llm_connection, database_connection, chat_session = (
        _build_clarification_pipeline_env(session, tmp_path, settings, email="clar3@example.com")
    )
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=json.dumps(
                {"needs_clarification": True, "question": "Which date column?"}
            )
        )

    result = run_sql_pipeline_skeleton(
        question="son ayki satışlar",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        conversation_messages=[],
        send_llm_chat=fake_send_chat,
    )

    generation_prompt = seen_requests[0].messages[1].content
    # Flag off: the prompt never offers the clarification option, and a clarification
    # response is not honored (it falls through to the normal no-SQL handling).
    assert "needs_clarification" not in generation_prompt
    assert "Clarification option" not in generation_prompt
    assert result.metadata["query_pipeline_status"] != "needs_clarification"
    assert "clarification" not in result.metadata


def test_run_sql_pipeline_skeleton_records_visualization_when_answer_fails(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        visualization_planner_enabled=True,
        visualization_planner_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.llm_result_sharing_enabled = True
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
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        if request.response_format == "json":
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        raise LLMClientError("answer synthesis provider failed")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        send_llm_chat=fake_send_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answer_synthesis_failed"
    assert result.metadata["answer_synthesis_status"] == "failed"
    assert result.metadata["answer_synthesis_error_detail"] == "answer synthesis provider failed"
    assert result.metadata["sql_execution_status"] == "succeeded"
    assert result.metadata["visualization"] == {
        "status": "table_only",
        "chart_type": "table",
        "confidence": 0.0,
        "title": "Result table",
        "reason": "Visualization planner fell back to a table.",
        "encoding": {},
        "sort": None,
        "limits": {},
        "validation_warnings": [
            "Answer synthesis failed; visualization planner was skipped."
        ],
        "fallback_reason": "Answer synthesis failed; visualization planner was skipped.",
        "selection_source": "fallback",
        "selection_reason": "Answer synthesis failed; visualization planner was skipped.",
        "provider_error_code": None,
        "response_format": None,
    }
    assert len(seen_requests) == 2


def test_run_sql_pipeline_skeleton_records_sql_and_answer_usage_events(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        visualization_planner_enabled=False,
        answer_synthesis_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.llm_result_sharing_enabled = True
    workspace.query_memory_embedding_sharing_enabled = True
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Metrics")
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

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if request.response_format == "json":
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                ),
                usage=LLMUsageMetadata(
                    input_tokens=120,
                    output_tokens=30,
                    total_tokens=150,
                ),
            )
        return LLMChatResult(
            content="TR",
            usage=LLMUsageMetadata(
                input_tokens=80,
                output_tokens=12,
                total_tokens=92,
            ),
        )

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=fake_send_chat,
    )

    usage_events = list_usage_events_for_workspace(session, workspace)
    event_by_operation = {event.operation_type: event for event in usage_events}
    sql_event = event_by_operation[UsageOperationType.SQL_GENERATION]
    answer_event = event_by_operation[UsageOperationType.ANSWER_SYNTHESIS]
    embedding_event = event_by_operation[UsageOperationType.EMBEDDING]
    assert result.metadata["query_pipeline_status"] == "answered"
    assert len(usage_events) == 3
    assert embedding_event.status == UsageEventStatus.SKIPPED
    assert embedding_event.error_code == "no_embedding"
    assert sql_event.status == UsageEventStatus.SUCCEEDED
    assert sql_event.user == user
    assert sql_event.chat_session == chat_session
    assert sql_event.llm_provider_connection == llm_connection
    assert sql_event.database_connection == database_connection
    assert sql_event.model == "gpt-test"
    assert sql_event.input_tokens == 120
    assert sql_event.output_tokens == 30
    assert sql_event.total_tokens == 150
    assert sql_event.duration_ms is not None
    assert sql_event.duration_ms >= 0
    assert sql_event.metadata_json["provider_type"] == "openai"
    assert sql_event.metadata_json["model"] == "gpt-test"
    assert sql_event.metadata_json["response_format"] == "json"
    assert sql_event.metadata_json["max_tokens"] == 3000
    assert isinstance(sql_event.metadata_json["latency_ms"], int)
    assert answer_event.status == UsageEventStatus.SUCCEEDED
    assert answer_event.input_tokens == 80
    assert answer_event.output_tokens == 12
    assert answer_event.total_tokens == 92


def test_run_sql_pipeline_skeleton_records_optional_llm_usage_events(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        llm_judge_enabled=True,
        visualization_planner_enabled=True,
        visualization_planner_llm_enabled=True,
    )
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
    workspace.llm_result_sharing_enabled = True
    workspace.query_memory_embedding_sharing_enabled = True
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Metrics")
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

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if "visualization planner" in request.messages[1].content:
            return LLMChatResult(
                content=(
                    '{"status":"chart","chart_type":"bar","confidence":0.86,'
                    '"title":"Revenue by country",'
                    '"reason":"The result compares revenue by country.",'
                    '"encoding":{"x":{"field":"country","type":"nominal"},'
                    '"y":{"field":"revenue","type":"quantitative"}},'
                    '"sort":{"field":"revenue","direction":"descending"},'
                    '"limits":{"max_categories":10}}'
                ),
                usage=LLMUsageMetadata(input_tokens=33, output_tokens=17, total_tokens=50),
            )
        if request.response_format == "json":
            if "Generated SQL:" in request.messages[1].content:
                return LLMChatResult(
                    content=(
                        '{"status":"passed","score":0.92,'
                        '"question_sql_alignment":"passed",'
                        '"result_answer_alignment":"passed",'
                        '"memory_usage_alignment":"not_applicable",'
                        '"issues":[],"summary":"The answer is grounded.",'
                        '"recommended_action":"allow_review"}'
                    ),
                    usage=LLMUsageMetadata(input_tokens=41, output_tokens=19, total_tokens=60),
                )
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country, revenue FROM orders ORDER BY revenue DESC",'
                    '"confidence":0.9,"explanation":"Lists revenue by country."}'
                ),
                usage=LLMUsageMetadata(input_tokens=120, output_tokens=30, total_tokens=150),
            )
        return LLMChatResult(
            content="TR has 120 total revenue.",
            usage=LLMUsageMetadata(input_tokens=80, output_tokens=12, total_tokens=92),
        )

    result = run_sql_pipeline_skeleton(
        question="Show revenue by country",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=fake_send_chat,
    )

    usage_events = list_usage_events_for_workspace(session, workspace)
    event_by_operation = {event.operation_type: event for event in usage_events}
    judge_event = event_by_operation[UsageOperationType.LLM_JUDGE]
    embedding_event = event_by_operation[UsageOperationType.EMBEDDING]
    assert result.metadata["query_pipeline_status"] == "answered"
    assert len(usage_events) == 4
    assert embedding_event.status == UsageEventStatus.SKIPPED
    assert embedding_event.error_code == "no_embedding"
    assert judge_event.status == UsageEventStatus.SUCCEEDED
    assert judge_event.input_tokens == 41
    assert judge_event.output_tokens == 19
    assert judge_event.total_tokens == 60
    assert judge_event.error_code is None
    assert UsageOperationType.VISUALIZATION_PLANNER not in event_by_operation


def test_run_sql_pipeline_skeleton_records_followup_suggestions_metadata_and_usage(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        followup_suggestions_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT NOT NULL)")
        )
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR'), ('US')"))

    user = create_user(session, email="follow@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Follow Analytics")
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Follow")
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
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        if request.messages[0].content == FOLLOWUP_SUGGESTION_SYSTEM_PROMPT:
            return LLMChatResult(
                content=(
                    '{"suggestions":["Break this down by month","Show the top 10 only"]}'
                ),
                usage=LLMUsageMetadata(input_tokens=51, output_tokens=17, total_tokens=68),
            )
        return LLMChatResult(
            content=(
                '{"sql":"SELECT country FROM orders ORDER BY country",'
                '"confidence":0.9,"explanation":"Lists countries by name."}'
            ),
            usage=LLMUsageMetadata(input_tokens=120, output_tokens=30, total_tokens=150),
        )

    result = run_sql_pipeline_skeleton(
        question="List countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=fake_send_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["followup_suggestions"] == {
        "status": "ok",
        "suggestions": ["Break this down by month", "Show the top 10 only"],
    }
    followup_request = seen_requests[-1]
    assert followup_request.response_format == "json"
    assert followup_request.max_tokens == 300
    assert "List countries" in followup_request.messages[1].content
    usage_events = list_usage_events_for_workspace(session, workspace)
    event_by_operation = {event.operation_type: event for event in usage_events}
    followup_event = event_by_operation[UsageOperationType.FOLLOWUP_SUGGESTIONS]
    assert followup_event.status == UsageEventStatus.SUCCEEDED
    assert followup_event.input_tokens == 51
    assert followup_event.output_tokens == 17
    assert followup_event.total_tokens == 68
    assert followup_event.error_code is None
    assert followup_event.metadata_json["response_format"] == "json"
    assert followup_event.metadata_json["max_tokens"] == 300


def test_run_sql_pipeline_skeleton_answers_even_when_followup_suggestions_fail(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        followup_suggestions_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT NOT NULL)")
        )
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="fail@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Fail Analytics")
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Fail")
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

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if request.messages[0].content == FOLLOWUP_SUGGESTION_SYSTEM_PROMPT:
            raise LLMClientError("followup provider failed")
        return LLMChatResult(
            content=(
                '{"sql":"SELECT country FROM orders ORDER BY country",'
                '"confidence":0.9,"explanation":"Lists countries by name."}'
            ),
        )

    result = run_sql_pipeline_skeleton(
        question="List countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=fake_send_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.assistant_content == "Result: country: TR."
    assert result.metadata["followup_suggestions"] == {
        "status": "error",
        "suggestions": [],
    }
    usage_events = list_usage_events_for_workspace(session, workspace)
    event_by_operation = {event.operation_type: event for event in usage_events}
    followup_event = event_by_operation[UsageOperationType.FOLLOWUP_SUGGESTIONS]
    assert followup_event.status == UsageEventStatus.FAILED
    assert followup_event.error_code == "LLMClientError"


@pytest.mark.parametrize(
    ("llm_content", "expected_status", "expected_error_code"),
    [
        ("not-json", "parse_failed", "parse_failed"),
        (
            '{"sql":null,"confidence":0.1,"explanation":"No safe SQL."}',
            "no_sql",
            "no_sql",
        ),
        (
            '{"sql":"DELETE FROM orders","confidence":0.4,"explanation":"Deletes orders."}',
            "validation_failed",
            "validation_failed",
        ),
        (
            '{"sql":"SELECT country FROM missing_orders","confidence":0.8,'
            '"explanation":"Lists countries."}',
            "schema_context_failed",
            "schema_context_retry",
        ),
    ],
)
def test_run_sql_pipeline_skeleton_records_failed_sql_generation_usage_events(
    tmp_path: Path,
    session: Session,
    llm_content: str,
    expected_status: str,
    expected_error_code: str,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))

    user = create_user(session, email="failure@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Failure Analytics")
    workspace.query_memory_embedding_sharing_enabled = True
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Metrics")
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
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=lambda *_args: LLMChatResult(
            content=llm_content,
            usage=LLMUsageMetadata(input_tokens=10, output_tokens=3, total_tokens=13),
        ),
    )

    usage_events = list_usage_events_for_workspace(session, workspace)
    event_by_operation = {event.operation_type: event for event in usage_events}
    sql_event = event_by_operation[UsageOperationType.SQL_GENERATION]
    assert result.metadata["query_pipeline_status"] == expected_status
    expected_usage_event_count = 3 if expected_status == "schema_context_failed" else 2
    assert len(usage_events) == expected_usage_event_count
    assert sql_event.status == UsageEventStatus.FAILED
    assert sql_event.error_code == expected_error_code
    assert sql_event.input_tokens == 10
    assert sql_event.output_tokens == 3
    assert sql_event.total_tokens == 13


def test_run_sql_pipeline_skeleton_records_llm_judge_metadata_when_enabled(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        llm_judge_enabled=True,
        visualization_planner_enabled=False,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.llm_result_sharing_enabled = True
    workspace.query_memory_embedding_sharing_enabled = True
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
    seen_judge_prompts: list[str] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if request.response_format == "json":
            if "Generated SQL:" in request.messages[1].content:
                seen_judge_prompts.append(request.messages[1].content)
                return LLMChatResult(
                    content=(
                        '{"status":"passed","score":0.92,'
                        '"question_sql_alignment":"passed",'
                        '"result_answer_alignment":"passed",'
                        '"memory_usage_alignment":"not_applicable",'
                        '"issues":[],"summary":"The answer is grounded.",'
                        '"recommended_action":"allow_review"}'
                    )
                )
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        send_llm_chat=fake_send_chat,
    )

    assert result.assistant_content == "TR"
    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["llm_judge"] == {
        "status": "passed",
        "score": 0.92,
        "question_sql_alignment": "passed",
        "result_answer_alignment": "passed",
        "memory_usage_alignment": "not_applicable",
        "issues": [],
        "summary": "The answer is grounded.",
        "recommended_action": "allow_review",
    }
    assert seen_judge_prompts
    assert "sk-test-secret" not in seen_judge_prompts[0]
    assert "TR" in seen_judge_prompts[0]


def test_run_sql_pipeline_skeleton_records_visualization_metadata_when_enabled(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        visualization_planner_enabled=True,
        visualization_planner_llm_enabled=True,
        visualization_planner_max_result_rows=1,
    )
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
    workspace.llm_result_sharing_enabled = True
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
    seen_visualization_prompts: list[str] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if "visualization planner" in request.messages[1].content:
            seen_visualization_prompts.append(request.messages[1].content)
            return LLMChatResult(
                content=(
                    '{"status":"chart","chart_type":"bar","confidence":0.86,'
                    '"title":"Revenue by country",'
                    '"reason":"The result compares revenue by country.",'
                    '"encoding":{"x":{"field":"country","type":"nominal"},'
                    '"y":{"field":"revenue","type":"quantitative"}},'
                    '"sort":{"field":"revenue","direction":"descending"},'
                    '"limits":{"max_categories":10}}'
                )
            )
        if request.response_format == "json":
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country, revenue FROM orders ORDER BY revenue DESC",'
                    '"confidence":0.9,"explanation":"Lists revenue by country."}'
                )
            )
        return LLMChatResult(content="TR has 120 total revenue.")

    result = run_sql_pipeline_skeleton(
        question="Show revenue by country",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        send_llm_chat=fake_send_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["visualization"] == {
        "status": "chart",
        "chart_type": "bar",
        "confidence": 0.8,
        "title": "Revenue by Country",
        "reason": "A category compared by a measure reads best as a bar chart.",
        "encoding": {
            "x": {"field": "country", "type": "nominal"},
            "y": {"field": "revenue", "type": "quantitative"},
        },
        "sort": {"field": "revenue", "direction": "descending"},
        "limits": {"max_categories": 10},
        "validation_warnings": [],
        "fallback_reason": None,
        "selection_source": "deterministic",
        "selection_reason": "Deterministic pre-classifier matched a confident bar shape.",
        "provider_error_code": None,
        "response_format": None,
    }
    assert seen_visualization_prompts == []


def test_run_sql_pipeline_skeleton_keeps_answer_when_llm_judge_fails(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        llm_judge_enabled=True,
        visualization_planner_enabled=False,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.llm_result_sharing_enabled = True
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

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if request.response_format == "json":
            if "Generated SQL:" in request.messages[1].content:
                raise LLMClientError("judge failed")
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        send_llm_chat=fake_send_chat,
    )

    assert result.assistant_content == "TR"
    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["llm_judge"] == {
        "status": "error",
        "score": 0.0,
        "question_sql_alignment": "not_applicable",
        "result_answer_alignment": "not_applicable",
        "memory_usage_alignment": "not_applicable",
        "issues": ["LLM judge provider request failed."],
        "summary": "LLM judge provider request failed.",
        "recommended_action": "needs_review",
    }


def test_run_sql_pipeline_skeleton_uses_cached_schema_snapshot(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        visualization_planner_enabled=False,
        answer_synthesis_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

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
    snapshot = create_database_schema_snapshot(
        session,
        workspace,
        database_connection,
        schema=DatabaseSchemaMetadata(
            tables=[
                DatabaseTableMetadata(
                    name="orders",
                    columns=[
                        DatabaseColumnMetadata(
                            name="country",
                            data_type="TEXT",
                            is_nullable=True,
                        )
                    ],
                )
            ]
        ),
    )

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        """Return deterministic SQL and answer responses for snapshot tests."""

        if request.response_format == "json":
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        send_llm_chat=fake_send_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["schema_source"] == "snapshot"
    assert result.metadata["schema_hash"] == snapshot.schema_hash


def test_run_sql_pipeline_skeleton_includes_approved_memory_context(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        embedding_provider_type="fake",
        embedding_dimensions=4,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)")
        )
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.llm_result_sharing_enabled = True
    workspace.query_memory_embedding_sharing_enabled = True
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
    snapshot = create_database_schema_snapshot(
        session,
        workspace,
        database_connection,
        schema=DatabaseSchemaMetadata(
            tables=[
                DatabaseTableMetadata(
                    name="orders",
                    columns=[
                        DatabaseColumnMetadata(
                            name="country",
                            data_type="TEXT",
                            is_nullable=True,
                        )
                    ],
                )
            ]
        ),
    )
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Show countries",
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "TR",
        role=ChatMessageRole.ASSISTANT,
    )
    candidate = maybe_create_query_memory_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        user_message=user_message,
        assistant_message=assistant_message,
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "schema_hash": snapshot.schema_hash,
            "sql_generation": {
                "sql": "SELECT country FROM orders",
                "sql_hash": "sql-hash-123",
                "confidence": 0.91,
                "explanation": "Lists countries.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {"columns": ["country"], "row_count": 1},
        },
    )
    assert candidate is not None
    update_query_memory_candidate_review(
        candidate,
        reviewer=user,
        status=QueryMemoryCandidateStatus.APPROVED,
    )
    embedding = ensure_query_memory_embedding(session, candidate, settings)
    assert embedding is not None
    embedding.embedding_json = create_fake_embedding("Show countries", dimensions=4).embedding
    seen_prompts: list[str] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        """Return deterministic SQL and answer responses for memory context tests."""

        if request.response_format == "json":
            seen_prompts.append(request.messages[1].content)
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        conversation_messages=[user_message, assistant_message],
        send_llm_chat=fake_send_chat,
    )

    usage_events = list_usage_events_for_workspace(session, workspace)
    event_by_operation = {event.operation_type: event for event in usage_events}
    embedding_event = event_by_operation[UsageOperationType.EMBEDDING]
    memory_retrieval = result.metadata["memory_retrieval"]
    conversation_context = result.metadata["conversation_context"]
    assert isinstance(memory_retrieval, dict)
    assert isinstance(conversation_context, dict)
    assert memory_retrieval["status"] == "used"
    assert memory_retrieval["backend"] == "json_python"
    assert memory_retrieval["matched_memory_ids"] == [str(candidate.id)]
    assert conversation_context == {
        "status": "used",
        "message_count": 2,
        "max_messages": 6,
    }
    memory_prompt_context = json.loads(
        seen_prompts[0].split("Relevant memory examples:\n", 1)[1].split(
            "\n\nRecent conversation context:",
            1,
        )[0]
    )
    assert memory_prompt_context["strategy"] == {
        "action": "adapt_top_sql",
        "top_memory_id": str(candidate.id),
        "top_similarity_score": 1.0,
        "strong_similarity_threshold": 0.9,
        "require_schema_compatibility": True,
    }
    assert "approved_sql" in seen_prompts[0]
    assert "SELECT country FROM orders" in seen_prompts[0]
    assert "Recent conversation context" in seen_prompts[0]
    assert "recent_messages" in seen_prompts[0]
    assert len(usage_events) == 3
    assert embedding_event.status == UsageEventStatus.SUCCEEDED
    assert embedding_event.user == user
    assert embedding_event.chat_session == chat_session
    assert embedding_event.database_connection == database_connection
    assert embedding_event.llm_provider_connection is None
    assert embedding_event.model == "fake-deterministic"
    assert embedding_event.input_tokens is None
    assert embedding_event.output_tokens is None
    assert embedding_event.total_tokens is None
    assert embedding_event.error_code is None
    assert embedding_event.metadata_json == {
        "provider_type": "fake",
        "backend": "json_python",
        "retrieval_status": "used",
        "retrieval_fallback_reason": None,
        "scope": "query_memory_retrieval",
    }


def test_run_sql_pipeline_skeleton_records_skipped_embedding_when_no_memory_exists(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        embedding_provider_type=None,
        answer_synthesis_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="no-memory@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="No Memory Analytics")
    workspace.llm_result_sharing_enabled = True
    workspace.query_memory_embedding_sharing_enabled = True
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Metrics")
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
    seen_requests: list[LLMChatRequest] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        if request.response_format == "json":
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=fake_send_chat,
    )

    usage_events = list_usage_events_for_workspace(session, workspace)
    event_by_operation = {event.operation_type: event for event in usage_events}
    embedding_event = event_by_operation[UsageOperationType.EMBEDDING]
    memory_retrieval = result.metadata["memory_retrieval"]
    assert isinstance(memory_retrieval, dict)
    assert memory_retrieval["status"] == "no_embedding"
    assert len(seen_requests) == 2
    assert len(usage_events) == 3
    assert embedding_event.status == UsageEventStatus.SKIPPED
    assert embedding_event.error_code == "no_embedding"
    assert embedding_event.metadata_json == {
        "provider_type": None,
        "backend": "json_python",
        "retrieval_status": "no_embedding",
        "retrieval_fallback_reason": "no_embedding",
        "scope": "query_memory_retrieval",
    }


def test_run_sql_pipeline_skeleton_excludes_schema_mismatch_memory_from_prompt(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        embedding_provider_type="fake",
        embedding_dimensions=4,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.query_memory_embedding_sharing_enabled = True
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
    create_database_schema_snapshot(
        session,
        workspace,
        database_connection,
        schema=DatabaseSchemaMetadata(
            tables=[
                DatabaseTableMetadata(
                    name="orders",
                    columns=[
                        DatabaseColumnMetadata(
                            name="country",
                            data_type="TEXT",
                            is_nullable=True,
                        )
                    ],
                )
            ]
        ),
    )
    chat_session = create_chat_session(session, user, workspace, "Revenue")
    user_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Show old countries",
    )
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        "Old answer",
        role=ChatMessageRole.ASSISTANT,
    )
    candidate = maybe_create_query_memory_candidate(
        session,
        user=user,
        workspace=workspace,
        database_connection=database_connection,
        user_message=user_message,
        assistant_message=assistant_message,
        pipeline_metadata={
            "query_pipeline_status": "answered",
            "schema_hash": "old-schema-hash",
            "sql_generation": {
                "sql": "SELECT old_country FROM old_orders",
                "sql_hash": "sql-hash-old",
                "confidence": 0.91,
                "explanation": "Old schema query.",
            },
            "sql_validation": {"is_valid": True, "errors": []},
            "sql_execution_status": "succeeded",
            "sql_execution": {"columns": ["old_country"], "row_count": 1},
        },
    )
    assert candidate is not None
    update_query_memory_candidate_review(
        candidate,
        reviewer=user,
        status=QueryMemoryCandidateStatus.APPROVED,
    )
    embedding = ensure_query_memory_embedding(session, candidate, settings)
    assert embedding is not None
    embedding.embedding_json = create_fake_embedding("Show countries", dimensions=4).embedding
    seen_prompts: list[str] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if request.response_format == "json":
            seen_prompts.append(request.messages[1].content)
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        send_llm_chat=fake_send_chat,
    )

    memory_retrieval = result.metadata["memory_retrieval"]
    assert isinstance(memory_retrieval, dict)
    assert memory_retrieval["matched_memory_ids"] == [str(candidate.id)]
    assert memory_retrieval["matches"] == [
        {
            "id": str(candidate.id),
            "score": 1.0,
            "schema_hash": "old-schema-hash",
            "schema_hash_matches": False,
        }
    ]
    assert "SELECT old_country FROM old_orders" not in seen_prompts[0]
    assert "Relevant memory examples:" in seen_prompts[0]
    assert "none\n\nRecent conversation context:" in seen_prompts[0]


def test_run_sql_pipeline_skeleton_keeps_running_when_memory_retrieval_fails(
    tmp_path: Path,
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        sql_generation_include_routine_context=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    workspace.query_memory_embedding_sharing_enabled = True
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

    def raise_retrieval_error(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("retrieval backend unavailable")

    monkeypatch.setattr(
        query_pipeline_service,
        "retrieve_approved_query_memories",
        raise_retrieval_error,
    )

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        if request.response_format == "json":
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        send_llm_chat=fake_send_chat,
    )

    memory_retrieval = result.metadata["memory_retrieval"]
    assert result.metadata["query_pipeline_status"] == "answered"
    assert isinstance(memory_retrieval, dict)
    assert memory_retrieval["status"] == "failed"
    assert memory_retrieval["backend"] == "none"
    assert memory_retrieval["fallback_reason"] == "retrieval_failed"


def test_run_sql_pipeline_skeleton_uses_cached_routine_snapshot(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        sql_generation_include_routine_context=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR')"))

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
    snapshot = create_database_routine_snapshot(
        session,
        workspace,
        database_connection,
        routines=DatabaseRoutinesMetadata(
            routines=[
                DatabaseRoutineMetadata(
                    schema_name=None,
                    name="top_countries",
                    routine_type="FUNCTION",
                    return_type="TEXT",
                    parameters=[
                        DatabaseRoutineParameterMetadata(
                            name="limit_count",
                            data_type="integer",
                            mode="IN",
                            ordinal_position=1,
                        )
                    ],
                )
            ]
        ),
    )
    seen_prompts: list[str] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        """Return deterministic SQL and answer responses for routine snapshot tests."""

        if request.response_format == "json":
            seen_prompts.append(request.messages[1].content)
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT country FROM orders","confidence":0.9,'
                    '"explanation":"Lists countries."}'
                )
            )
        return LLMChatResult(content="TR")

    result = run_sql_pipeline_skeleton(
        question="Show countries",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        send_llm_chat=fake_send_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["routine_source"] == "snapshot"
    assert result.metadata["routine_hash"] == snapshot.routine_hash
    assert "top_countries" in seen_prompts[0]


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
    assert result.metadata["query_safety"] == {
        "status": "skipped",
        "checks": {
            "validation_passed": False,
            "schema_references_known": False,
            "dialect_available": True,
        },
        "warnings": ["SQL validation did not pass."],
    }
    assert result.metadata["quality_judge"] == {
        "status": "failed",
        "mode": "deterministic",
        "question_sql_alignment": "failed",
        "result_answer_alignment": "not_run",
        "memory_usage_alignment": "not_run",
        "score": 0.0,
        "warnings": [
            "Generated SQL failed read-only validation.",
            "SQL execution did not start.",
        ],
        "error_code": "quality_check_failed",
    }


def test_run_sql_pipeline_retries_once_for_unknown_schema_reference(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        visualization_planner_enabled=False,
        answer_synthesis_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO orders (id) VALUES (1)"))

    user = create_user(session, email="retry@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Retry Analytics")
    workspace.llm_result_sharing_enabled = True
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
    create_database_schema_snapshot(
        session,
        workspace,
        database_connection,
        DatabaseSchemaMetadata(
            tables=[
                DatabaseTableMetadata(
                    name="orders",
                    columns=[
                        DatabaseColumnMetadata(
                            name="id",
                            data_type="INTEGER",
                            is_nullable=False,
                        )
                    ],
                    primary_key_columns=["id"],
                ),
                *[
                    DatabaseTableMetadata(
                        name=f"extra_{index}",
                        columns=[
                            DatabaseColumnMetadata(
                                name="id",
                                data_type="INTEGER",
                                is_nullable=False,
                            )
                        ],
                    )
                    for index in range(20)
                ],
            ]
        ),
    )
    chat_session = create_chat_session(session, workspace=workspace, user=user)
    calls: list[LLMChatRequest] = []

    def fake_send_llm_chat(*_args: object) -> LLMChatResult:
        request = _args[2]
        assert isinstance(request, LLMChatRequest)
        calls.append(request)
        if len(calls) == 1:
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT id FROM missing_orders",'
                    '"confidence":0.8,"explanation":"Uses a guessed table."}'
                )
            )
        if len(calls) == 2:
            assert "expanded_retry" in request.messages[1].content
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT id FROM orders",'
                    '"confidence":0.95,"explanation":"Uses the orders table."}'
                )
            )
        return LLMChatResult(content="Order 1 was returned.")

    result = run_sql_pipeline_skeleton(
        question="show order ids",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=fake_send_llm_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["schema_retry"] == {
        "attempted": True,
        "reason": "unknown_schema_reference",
        "previous_warnings": ["Unknown table referenced: missing_orders"],
    }
    assert result.metadata["schema_context"]["mode"] == "expanded_retry"
    assert result.metadata["sql_generation"]["sql"] == "SELECT id FROM orders"
    assert len(calls) == 3


def test_run_sql_pipeline_repairs_execution_error_once(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        visualization_planner_enabled=False,
        answer_synthesis_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE orders (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL
                )
                """
            )
        )
        connection.execute(
            text(
                "INSERT INTO orders (created_at) VALUES "
                "('2026-01-10'), ('2026-01-12'), ('2026-02-01')"
            )
        )

    user = create_user(session, email="repair@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Repair Analytics")
    workspace.llm_result_sharing_enabled = True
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
    calls: list[LLMChatRequest] = []

    def fake_send_llm_chat(*_args: object) -> LLMChatResult:
        request = _args[2]
        assert isinstance(request, LLMChatRequest)
        calls.append(request)
        if request.messages[0].content.startswith("Repair one failed"):
            assert "DATE_TRUNC" in request.messages[1].content
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT substr(created_at, 1, 7) AS order_month, '
                    'COUNT(*) AS order_count FROM orders '
                    'GROUP BY substr(created_at, 1, 7) ORDER BY order_month",'
                    '"confidence":0.92,'
                    '"explanation":"Uses SQLite string slicing for months."}'
                )
            )
        if request.response_format == "json":
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT DATE_TRUNC(\'month\', created_at) AS order_month, '
                    'COUNT(*) AS order_count FROM orders '
                    'GROUP BY DATE_TRUNC(\'month\', created_at) ORDER BY order_month",'
                    '"confidence":0.86,'
                    '"explanation":"Groups orders by month."}'
                )
            )
        return LLMChatResult(content="January has 2 orders and February has 1 order.")

    result = run_sql_pipeline_skeleton(
        question="Show monthly order counts",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        send_llm_chat=fake_send_llm_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["schema_retry"]["execution_repair"] == {
        "attempted": True,
        "status": "succeeded",
    }
    assert result.metadata["sql_generation"]["sql"].startswith(
        "SELECT substr(created_at, 1, 7)"
    )
    assert result.metadata["sql_execution"]["rows"] == [
        {"order_month": "2026-01", "order_count": 2},
        {"order_month": "2026-02", "order_count": 1},
    ]
    assert len(calls) == 3
    # The successful repair is captured as a product-improvement signal so we
    # can study repair pairs without ever holding onto result rows.
    from sql_assistant.platform.models import ProductSignal, ProductSignalType

    signals = (
        session.query(ProductSignal)
        .filter_by(signal_type=ProductSignalType.REPAIR_PAIR)
        .all()
    )
    assert len(signals) == 1
    payload = signals[0].payload_json
    assert payload["succeeded"] is True
    assert payload["error_class"] == "ReadOnlyQueryExecutionError"
    assert "DATE_TRUNC" in payload["failed_sql"]
    assert payload["repaired_sql"].startswith("SELECT substr(created_at, 1, 7)")


def test_run_sql_pipeline_does_not_retry_readonly_validation_failure(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        visualization_planner_enabled=False,
        answer_synthesis_llm_enabled=True,
    )
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY)"))

    user = create_user(session, email="validation@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Validation Analytics")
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
    create_database_schema_snapshot(
        session,
        workspace,
        database_connection,
        DatabaseSchemaMetadata(tables=[DatabaseTableMetadata(name="orders")]),
    )
    calls = 0

    def fake_send_llm_chat(*_args: object) -> LLMChatResult:
        nonlocal calls
        calls += 1
        return LLMChatResult(
            content=(
                '{"sql":"DELETE FROM orders",'
                '"confidence":0.1,"explanation":"Unsafe mutation."}'
            )
        )

    result = run_sql_pipeline_skeleton(
        question="delete orders",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        send_llm_chat=fake_send_llm_chat,
    )

    assert result.metadata["query_pipeline_status"] == "validation_failed"
    assert result.metadata["sql_execution_status"] == "not_started"
    assert calls == 1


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


def test_parse_sql_generation_response_extracts_embedded_json_object() -> None:
    draft = parse_sql_generation_response(
        'Here is the SQL JSON:\n{"sql":"SELECT 1","confidence":0.8,'
        '"explanation":"Simple query."}\nDone.'
    )

    assert draft.sql == "SELECT 1"
    assert draft.confidence == 0.8
    assert draft.explanation == "Simple query."


def test_looks_like_reasoning_leak_detects_chain_of_thought() -> None:
    from sql_assistant.platform.query.query_pipeline_service import _looks_like_reasoning_leak

    leaked = (
        "We need answer Turkish. Need concise 1-3 sentences. The user asks about "
        "totals. row_count 20 row_limit 20."
    )
    clean = "B's Beverages en çok harcama yapan müşteridir: 210 sipariş."

    assert _looks_like_reasoning_leak(leaked) is True
    assert _looks_like_reasoning_leak(clean) is False

    # Turkish chain-of-thought must be caught too, while the bare word "kullanıcı"
    # in a legitimate answer must not trip the high-precision markers.
    turkish_leak = "Önce kullanıcı istiyor toplam geliri; adım adım düşünelim ve gruplayalım."
    turkish_clean = "En çok sipariş veren kullanıcı Ahmet, 42 siparişle başta."

    assert _looks_like_reasoning_leak(turkish_leak) is True
    assert _looks_like_reasoning_leak(turkish_clean) is False


def test_parse_sql_generation_response_prefers_final_json_from_reasoning() -> None:
    draft = parse_sql_generation_response(
        "Let me think. The shape could be {sql: ...} but I will verify.\n"
        'Final answer:\n{"sql":"SELECT 2","confidence":0.9,'
        '"explanation":"Counts rows."}'
    )

    assert draft.sql == "SELECT 2"
    assert draft.confidence == 0.9
    assert draft.explanation == "Counts rows."


def test_parse_sql_generation_response_accepts_direct_sql_text() -> None:
    draft = parse_sql_generation_response(
        """
        ```sql
        SELECT customer_id, SUM(total) AS revenue
        FROM orders
        GROUP BY customer_id;
        ```
        """
    )

    assert draft.sql == (
        "SELECT customer_id, SUM(total) AS revenue\n"
        "FROM orders\n"
        "GROUP BY customer_id;"
    )
    assert draft.confidence is None
    assert draft.explanation == "Provider returned SQL text instead of JSON."


def test_parse_sql_generation_response_recognizes_clarification_shape() -> None:
    draft = parse_sql_generation_response(
        '{"needs_clarification": true, "question": "Which date column?", '
        '"reason": "orders has order_date and ship_date"}'
    )

    assert draft.sql is None
    assert draft.clarification is not None
    assert draft.clarification.question == "Which date column?"
    assert draft.clarification.reason == "orders has order_date and ship_date"
    # The question is mirrored into the explanation so existing summary paths work.
    assert draft.explanation == "Which date column?"


def test_parse_sql_generation_response_clarification_reason_is_optional() -> None:
    draft = parse_sql_generation_response(
        '{"needs_clarification": true, "question": "Which metric did you mean?"}'
    )

    assert draft.clarification is not None
    assert draft.clarification.reason is None


def test_parse_sql_generation_response_rejects_clarification_without_question() -> None:
    # A malformed clarification (no usable question) must route through the normal
    # parse-failure error path, never crash and never surface an empty question.
    with pytest.raises(ValueError, match="missing a question"):
        parse_sql_generation_response('{"needs_clarification": true, "reason": "ambiguous"}')

    with pytest.raises(ValueError, match="missing a question"):
        parse_sql_generation_response('{"needs_clarification": true, "question": "   "}')


def test_parse_sql_generation_response_ignores_clarification_flag_when_false() -> None:
    draft = parse_sql_generation_response(
        '{"needs_clarification": false, "sql": "SELECT 1", "confidence": 0.9, '
        '"explanation": "Counts."}'
    )

    assert draft.sql == "SELECT 1"
    assert draft.clarification is None


def test_render_answer_synthesis_prompt_includes_result_and_execution_context() -> None:
    prompt = render_answer_synthesis_prompt(
        question="Show revenue by country",
        sql="SELECT country, revenue FROM orders",
        execution_metadata={
            "columns": ["country", "revenue"],
            "rows": [{"country": "TR", "revenue": 120}],
            "row_count": 1,
            "row_limit": 100,
            "duration_ms": 9,
        },
    )

    assert "Show revenue by country" in prompt
    assert "SELECT country, revenue FROM orders" in prompt
    assert '"country": "TR"' in prompt
    assert '"duration_ms": 9' in prompt
    assert "Do not output markdown tables" in prompt
    assert "Do not use bullet lists" in prompt
    # No response_language provided: the auto directive mirrors the question.
    assert "same language as the user question" in prompt
    assert "{response_language_directive}" not in prompt


@pytest.mark.parametrize(
    ("response_language", "expected_directive"),
    [
        ("auto", "same language as the user question"),
        ("tr", "Turkish"),
        ("en", "English"),
        # Missing-key safety: unknown settings degrade to the auto directive.
        ("de", "same language as the user question"),
        (None, "same language as the user question"),
    ],
)
def test_render_answer_synthesis_prompt_language_modes(
    response_language: str | None,
    expected_directive: str,
) -> None:
    prompt = render_answer_synthesis_prompt(
        question="Show revenue by country",
        sql="SELECT country, revenue FROM orders",
        execution_metadata={
            "columns": ["country", "revenue"],
            "rows": [{"country": "TR", "revenue": 120}],
            "row_count": 1,
            "row_limit": 100,
            "duration_ms": 9,
        },
        response_language=response_language,
    )

    assert expected_directive in prompt
    assert "{response_language_directive}" not in prompt


def _prompt_language_env(
    session: Session,
    tmp_path: Path,
) -> DatabaseConnection:
    """Create the database connection needed to render the generation prompt."""

    settings = Settings(fernet_key="test-fernet-key")
    user = create_user(session, email="lang@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Lang Analytics")
    return create_database_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Target SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(tmp_path / "lang.db"),
    )


@pytest.mark.parametrize(
    ("response_language", "expected_directive"),
    [
        ("auto", "same language as the user question"),
        ("tr", "Turkish"),
        ("en", "English"),
        ("nope", "same language as the user question"),
    ],
)
def test_render_sql_generation_prompt_language_modes(
    session: Session,
    tmp_path: Path,
    response_language: str,
    expected_directive: str,
) -> None:
    database_connection = _prompt_language_env(session, tmp_path)

    prompt = query_pipeline_service.render_sql_generation_prompt(
        question="Kaç sipariş var?",
        database_connection=database_connection,
        schema=DatabaseSchemaMetadata(tables=[DatabaseTableMetadata(name="orders")]),
        routines=None,
        response_language=response_language,
    )

    assert expected_directive in prompt
    assert "Write the `explanation`" in prompt
    assert "{response_language_directive}" not in prompt


def test_render_sql_generation_prompt_defaults_to_auto_language(
    session: Session,
    tmp_path: Path,
) -> None:
    # Callers that do not thread a language still render a valid prompt.
    database_connection = _prompt_language_env(session, tmp_path)

    prompt = query_pipeline_service.render_sql_generation_prompt(
        question="How many orders are there?",
        database_connection=database_connection,
        schema=DatabaseSchemaMetadata(tables=[DatabaseTableMetadata(name="orders")]),
        routines=None,
    )

    assert "same language as the user question" in prompt
    assert "{response_language_directive}" not in prompt


def test_clarification_directive_forbids_invented_identifiers() -> None:
    directive = query_pipeline_service.CLARIFICATION_AVAILABLE_DIRECTIVE

    assert "bu film" in directive
    assert "o müşteri" in directive
    assert "NEVER invent" in directive


def test_serialize_result_context_limits_rows_for_answer_synthesis() -> None:
    payload = json.loads(
        answer_synthesis_service.serialize_result_context(
            {
                "columns": ["id"],
                "rows": [{"id": value} for value in range(25)],
                "row_count": 25,
            }
        )
    )

    assert payload["row_count"] == 25
    assert payload["sample_row_count"] == 20
    assert payload["sample_rows"] == [{"id": value} for value in range(20)]


def test_serialize_result_context_truncates_large_text_cells() -> None:
    payload = json.loads(
        answer_synthesis_service.serialize_result_context(
            {
                "columns": ["description"],
                "rows": [{"description": "x" * 400}],
                "row_count": 1,
            }
        )
    )

    assert payload["sample_rows"] == [{"description": f"{'x' * 237}..."}]


def test_serialize_schema_context_filters_question_relevant_tables() -> None:
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="film",
                columns=[
                    DatabaseColumnMetadata(
                        name="film_id",
                        data_type="integer",
                        is_nullable=False,
                    ),
                    DatabaseColumnMetadata(
                        name="release_year",
                        data_type="integer",
                        is_nullable=True,
                    ),
                ],
                primary_key_columns=["film_id"],
            ),
            DatabaseTableMetadata(
                name="inventory",
                columns=[
                    DatabaseColumnMetadata(
                        name="inventory_id",
                        data_type="integer",
                        is_nullable=False,
                    ),
                    DatabaseColumnMetadata(
                        name="film_id",
                        data_type="integer",
                        is_nullable=False,
                    ),
                ],
                primary_key_columns=["inventory_id"],
                foreign_keys=[
                    DatabaseForeignKeyMetadata(
                        constrained_columns=["film_id"],
                        referred_table="film",
                        referred_columns=["film_id"],
                    )
                ],
            ),
            DatabaseTableMetadata(
                name="payment",
                columns=[
                    DatabaseColumnMetadata(
                        name="amount",
                        data_type="numeric",
                        is_nullable=False,
                    )
                ],
            ),
            *[
                DatabaseTableMetadata(
                    name=f"unrelated_{index}",
                    columns=[
                        DatabaseColumnMetadata(
                            name="id",
                            data_type="integer",
                            is_nullable=False,
                        )
                    ],
                )
                for index in range(10)
            ],
        ]
    )

    payload = json.loads(
        query_schema_context_service.serialize_schema_context(
            schema,
            question="2018 yılında yayınlanan filmler hangileri",
        )
    )

    assert payload["selection"] == {
        "mode": "deterministic_filtered",
        "table_count": 2,
        "total_table_count": 13,
        "selected_tables": ["film", "inventory"],
        "omitted_table_count": 11,
        "available_table_count": 13,
        "omitted_detailed_table_count": 11,
        "selection_confidence": 1.0,
        "selection_sources": ["question"],
    }
    assert len(payload["available_tables"]) == 13
    assert [table["name"] for table in payload["tables"]] == ["film", "inventory"]


def test_serialize_schema_context_keeps_small_schema_full() -> None:
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(name="customer"),
            DatabaseTableMetadata(name="payment"),
        ]
    )

    payload = json.loads(
        query_schema_context_service.serialize_schema_context(
            schema,
            question="müşterileri listele",
        )
    )

    assert payload["selection"] == {
        "mode": "full",
        "table_count": 2,
        "total_table_count": 2,
        "selected_tables": ["customer", "payment"],
        "omitted_table_count": 0,
        "available_table_count": 2,
        "omitted_detailed_table_count": 0,
        "selection_confidence": 1.0,
        "selection_sources": ["full_schema"],
    }
    assert [table["name"] for table in payload["tables"]] == ["customer", "payment"]


def test_serialize_schema_context_bounds_large_schema_without_metadata_match() -> None:
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name=f"table_{index}",
                columns=[
                    DatabaseColumnMetadata(
                        name="id",
                        data_type="integer",
                        is_nullable=False,
                    )
                ],
            )
            for index in range(14)
        ]
    )

    payload = json.loads(
        query_schema_context_service.serialize_schema_context(
            schema,
            question="müşterileri listele",
        )
    )

    assert payload["selection"]["mode"] == "deterministic_filtered"
    assert payload["selection"]["table_count"] == 8
    assert payload["selection"]["total_table_count"] == 14
    assert payload["selection"]["omitted_table_count"] == 6
    assert payload["selection"]["selection_confidence"] == 0.0
    assert len(payload["available_tables"]) == 14


def test_build_schema_prompt_context_prioritizes_required_tables_over_limit() -> None:
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name=f"table_{index}",
                columns=[
                    DatabaseColumnMetadata(
                        name="id",
                        data_type="integer",
                        is_nullable=False,
                    )
                ],
                foreign_keys=[
                    DatabaseForeignKeyMetadata(
                        constrained_columns=["id"],
                        referred_table="table_12",
                        referred_columns=["id"],
                    )
                ]
                if index == 13
                else [],
            )
            for index in range(14)
        ]
    )

    context = query_pipeline_service.build_schema_prompt_context(
        schema,
        question="no matching metadata",
        required_table_sources={"table_13": ("conversation",)},
    )
    payload = json.loads(context.context)

    assert payload["selection"]["table_count"] == 8
    assert "table_13" in payload["selection"]["selected_tables"]
    assert "table_12" in payload["selection"]["selected_tables"]
    assert payload["selection"]["selection_sources"] == [
        "conversation",
        "fk_neighbor",
        "question",
    ]
    assert payload["available_tables"][13]["columns"] == ["id:numeric"]


def test_build_schema_prompt_context_supports_expanded_retry() -> None:
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name=f"table_{index}",
                columns=[
                    DatabaseColumnMetadata(
                        name="id",
                        data_type="integer",
                        is_nullable=False,
                    )
                ],
            )
            for index in range(20)
        ]
    )

    context = query_pipeline_service.build_schema_prompt_context(
        schema,
        question="no matching metadata",
        expanded=True,
    )
    payload = json.loads(context.context)

    assert context.metadata["mode"] == "expanded_retry"
    assert payload["selection"]["mode"] == "expanded_retry"
    assert payload["selection"]["table_count"] == 16
    assert payload["selection"]["omitted_table_count"] == 4


def test_parse_schema_context_selector_response_rejects_unknown_tables() -> None:
    schema = DatabaseSchemaMetadata(tables=[DatabaseTableMetadata(name="orders")])

    with pytest.raises(ValueError, match="unknown table names"):
        query_schema_context_service.parse_schema_context_selector_response(
            '{"table_names":["missing_orders"],"routine_names":[],"confidence":0.5,"reason":"x"}',
            schema=schema,
            routines=None,
        )


def test_schema_context_selector_can_drive_llm_selected_prompt_context(
    session: Session,
) -> None:
    settings = Settings(
        fernet_key="test-fernet-key",
        answer_synthesis_llm_enabled=True,
        schema_context_selector_llm_enabled=True,
    )
    user = create_user(session, email="selector@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Selector Analytics")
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
        database_name=":memory:",
    )
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(name="orders"),
            DatabaseTableMetadata(name="payments"),
            *[DatabaseTableMetadata(name=f"extra_{index}") for index in range(20)],
        ]
    )

    seen_requests: list[LLMChatRequest] = []

    def send_selector_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_requests.append(request)
        return LLMChatResult(
            content=(
                '{"table_names":["orders","payments"],"routine_names":[],'
                '"confidence":0.91,"reason":"Orders and payments are needed."}'
            )
        )

    selector_result = query_pipeline_service.run_schema_context_selector(
        question="show order payments",
        database_connection=database_connection,
        schema=schema,
        routines=None,
        llm_connection=llm_connection,
        settings=settings,
        timeout_seconds=3.5,
        send_llm_chat=send_selector_chat,
    )
    context = query_pipeline_service.build_schema_prompt_context(
        schema,
        question="show order payments",
        selected_table_names=selector_result.table_names,
    )

    assert selector_result.status == "used"
    assert seen_requests[0].timeout_seconds == 3.5
    assert context.metadata["mode"] == "llm_selected"
    assert context.metadata["selected_tables"] == ["orders", "payments"]


def test_serialize_schema_context_truncates_prompt_metadata_values() -> None:
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="x" * 400,
                columns=[
                    DatabaseColumnMetadata(
                        name="description",
                        data_type="x" * 400,
                        is_nullable=True,
                    )
                ],
                primary_key_columns=["x" * 400],
                foreign_keys=[
                    DatabaseForeignKeyMetadata(
                        constrained_columns=["x" * 400],
                        referred_table="x" * 400,
                        referred_columns=["x" * 400],
                    )
                ],
            )
        ]
    )

    payload = json.loads(query_schema_context_service.serialize_schema_context(schema))
    table = payload["tables"][0]

    assert table["name"] == f"{'x' * 237}..."
    assert table["columns"][0]["type"] == f"{'x' * 237}..."
    assert table["primary_key_columns"] == [f"{'x' * 237}..."]
    assert table["foreign_keys"][0]["referred_table"] == f"{'x' * 237}..."


def test_serialize_routine_context_filters_question_relevant_routines() -> None:
    routines = DatabaseRoutinesMetadata(
        routines=[
            DatabaseRoutineMetadata(
                schema_name="public",
                name="film_in_stock",
                routine_type="FUNCTION",
                return_type="integer",
            ),
            DatabaseRoutineMetadata(
                schema_name="public",
                name="rewards_report",
                routine_type="FUNCTION",
                return_type="record",
            ),
        ]
    )

    payload = json.loads(
        query_pipeline_service.serialize_routine_context(
            routines,
            question="film stock durumunu göster",
        )
    )

    assert payload["selection"] == {
        "mode": "filtered",
        "routine_count": 1,
        "total_routine_count": 2,
    }
    assert [routine["name"] for routine in payload["routines"]] == ["film_in_stock"]


def test_serialize_routine_context_truncates_prompt_metadata_values() -> None:
    routines = DatabaseRoutinesMetadata(
        routines=[
            DatabaseRoutineMetadata(
                schema_name="public",
                name="x" * 400,
                routine_type="FUNCTION",
                return_type="x" * 400,
                parameters=[
                    DatabaseRoutineParameterMetadata(
                        name="x" * 400,
                        data_type="x" * 400,
                        mode="IN",
                        ordinal_position=1,
                    )
                ],
            )
        ]
    )

    payload = json.loads(query_pipeline_service.serialize_routine_context(routines))
    routine = payload["routines"][0]

    assert routine["name"] == f"{'x' * 237}..."
    assert routine["return_type"] == f"{'x' * 237}..."
    assert routine["parameters"][0]["name"] == f"{'x' * 237}..."
    assert routine["parameters"][0]["type"] == f"{'x' * 237}..."


def test_resolve_query_row_limit_uses_default_without_explicit_count() -> None:
    decision = query_pipeline_service.resolve_query_row_limit("Personelleri listele")

    assert decision.row_limit == 20
    assert decision.source == "default"
    assert decision.requested_row_limit is None


def test_resolve_query_row_limit_uses_bounded_explicit_count() -> None:
    decision = query_pipeline_service.resolve_query_row_limit("ilk 250 müşteriyi göster")

    assert decision.row_limit == 100
    assert decision.source == "user_requested_capped"
    assert decision.requested_row_limit == 250


def test_resolve_query_row_limit_ignores_date_window_counts() -> None:
    decision = query_pipeline_service.resolve_query_row_limit(
        "Son 30 gün içinde en çok ödeme yapan müşterileri listele"
    )

    assert decision.row_limit == 20
    assert decision.source == "default"
    assert decision.requested_row_limit is None


def test_result_coverage_warns_when_broad_scope_returns_partial_entity_rows(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE staff (staff_id INTEGER PRIMARY KEY, name TEXT)"))
        connection.execute(
            text("CREATE TABLE rental (rental_id INTEGER PRIMARY KEY, staff_id INTEGER)")
        )
        connection.execute(text("INSERT INTO staff (staff_id, name) VALUES (1, 'Ada')"))
        connection.execute(text("INSERT INTO staff (staff_id, name) VALUES (2, 'Grace')"))
        connection.execute(text("INSERT INTO staff (staff_id, name) VALUES (3, 'Linus')"))
        connection.execute(text("INSERT INTO rental (rental_id, staff_id) VALUES (10, 1)"))
        connection.execute(text("INSERT INTO rental (rental_id, staff_id) VALUES (11, 2)"))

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
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="staff",
                columns=[],
                primary_key_columns=["staff_id"],
                foreign_keys=[],
                indexes=[],
            ),
            DatabaseTableMetadata(
                name="rental",
                columns=[],
                primary_key_columns=["rental_id"],
                foreign_keys=[
                    DatabaseForeignKeyMetadata(
                        constrained_columns=["staff_id"],
                        referred_table="staff",
                        referred_columns=["staff_id"],
                    )
                ],
                indexes=[],
            ),
        ]
    )

    coverage = query_pipeline_service.evaluate_result_coverage(
        question="Her personelin kiralama sayısını göster",
        sql="SELECT staff_id, COUNT(*) AS rental_count FROM rental GROUP BY staff_id",
        schema=schema,
        database_connection=database_connection,
        settings=settings,
        dialect="sqlite",
        execution_metadata={
            "columns": ["staff_id", "rental_count"],
            "row_count": 2,
            "row_limit": 20,
        },
    )

    assert coverage["status"] == "warning"
    assert coverage["candidate_tables"] == ["staff"]
    assert coverage["table_counts"] == {"staff": 3}
    assert coverage["warnings"] == [
        "Result may not cover every staff row; staff has 3 rows but the query returned 2 rows."
    ]


def test_execute_readonly_query_returns_bounded_rows(
    tmp_path: Path,
    session: Session,
) -> None:
    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "target.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT)"))
        connection.execute(text("INSERT INTO orders (country) VALUES ('TR'), ('US'), ('DE')"))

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
    assert result.timeout_seconds == 5
    assert result.timeout_enforced is False


def test_mysql_readonly_session_enforces_statement_timeout() -> None:
    fake_connection = RecordingConnection()

    _configure_readonly_session(
        fake_connection,
        DatabaseProviderType.MYSQL,
        timeout_seconds=7,
    )

    assert fake_connection.statements == [
        "SET SESSION max_execution_time = :timeout_ms",
        "SET TRANSACTION READ ONLY",
    ]
    assert fake_connection.parameters == [{"timeout_ms": 7000}, None]
    assert _is_statement_timeout_enforced(DatabaseProviderType.MYSQL) is True


def test_postgresql_readonly_session_sets_timeout_without_bound_parameter() -> None:
    fake_connection = RecordingConnection()

    _configure_readonly_session(
        fake_connection,
        DatabaseProviderType.POSTGRESQL,
        timeout_seconds=7,
    )

    assert fake_connection.statements == [
        "SET TRANSACTION READ ONLY",
        "SET LOCAL statement_timeout = 7000",
    ]
    assert fake_connection.parameters == [None, None]
    assert _is_statement_timeout_enforced(DatabaseProviderType.POSTGRESQL) is True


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


class RecordingConnection:
    """Minimal SQLAlchemy-like connection for session configuration tests."""

    def __init__(self) -> None:
        self.statements: list[str] = []
        self.parameters: list[dict[str, object] | None] = []

    def execute(self, statement: object, parameters: dict[str, object] | None = None) -> None:
        self.statements.append(str(statement))
        self.parameters.append(parameters)


def _build_policy_pipeline_env(
    session: Session,
    tmp_path: Path,
    settings: Settings,
) -> dict[str, object]:
    """Owner + member + SQLite target with a country-column deny rule."""

    target_database_path = tmp_path / "policy.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE orders (id INTEGER PRIMARY KEY, country TEXT NOT NULL)")
        )
        connection.execute(
            text(
                "INSERT INTO orders (country) VALUES "
                "('POLICY_SAMPLE_DO_NOT_SEND'), ('SAFE_OTHER')"
            )
        )

    owner = create_user(session, email="policy-owner@example.com", password="Correct-password1!")
    member = create_user(
        session, email="policy-member@example.com", password="Correct-password1!"
    )
    workspace = create_workspace(session, owner=owner, name="Policy Analytics")
    session.add(
        WorkspaceMember(
            workspace_id=workspace.id, user_id=member.id, role=WorkspaceRole.MEMBER
        )
    )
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
    session.add(
        DataAccessPolicyRule(
            workspace_id=workspace.id,
            database_connection_id=database_connection.id,
            rule_type=DataAccessPolicyRuleType.DENY_COLUMN,
            table_name="orders",
            column_name="country",
        )
    )
    session.commit()
    return {
        "owner": owner,
        "member": member,
        "workspace": workspace,
        "llm_connection": llm_connection,
        "database_connection": database_connection,
    }


def _policy_fake_send_chat(
    _connection: LLMProviderConnection,
    _settings: Settings,
    _request: LLMChatRequest,
) -> LLMChatResult:
    return LLMChatResult(
        content=(
            '{"sql":"SELECT country FROM orders ORDER BY country",'
            '"confidence":0.9,"explanation":"Lists countries by name."}'
        )
    )


def test_pipeline_policy_denies_member_before_execution(
    session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", visualization_planner_enabled=False)
    env = _build_policy_pipeline_env(session, tmp_path, settings)
    chat_session = create_chat_session(
        session,
        env["member"],  # type: ignore[arg-type]
        env["workspace"],  # type: ignore[arg-type]
        "Policy conversation",
    )
    prior_message = create_chat_message(
        session,
        env["member"],  # type: ignore[arg-type]
        env["workspace"],  # type: ignore[arg-type]
        chat_session,
        "PREVIOUS_POLICY_SECRET",
        role=ChatMessageRole.ASSISTANT,
        metadata={
            "sql_generation": {"sql_hash": "old"},
            "sql_execution": {
                "columns": ["country"],
                "rows": [{"country": "PREVIOUS_RESULT_SECRET"}],
                "row_count": 1,
            },
        },
    )
    captured_prompts: list[str] = []

    def capture_prompt(
        connection: LLMProviderConnection,
        request_settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        captured_prompts.append("\n".join(message.content for message in request.messages))
        return _policy_fake_send_chat(connection, request_settings, request)

    def forbid_execution(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("execution must never run for a policy-denied statement")

    monkeypatch.setattr(query_pipeline_service, "execute_readonly_query", forbid_execution)

    result = run_sql_pipeline_skeleton(
        question="List countries",
        llm_connection=env["llm_connection"],
        database_connection=env["database_connection"],
        settings=settings,
        platform_session=session,
        user=env["member"],
        chat_session=chat_session,
        conversation_messages=[prior_message],
        send_llm_chat=capture_prompt,
    )

    assert result.metadata["query_pipeline_status"] == "policy_denied"
    assert result.metadata["sql_execution_status"] == "not_started"
    policy_metadata = result.metadata["data_access_policy"]
    assert isinstance(policy_metadata, dict)
    assert policy_metadata["status"] == "denied"
    assert policy_metadata["rule_count"] == 1
    assert any("orders.country" in violation for violation in policy_metadata["violations"])
    assert "data access policy" in result.assistant_content
    assert "POLICY_SAMPLE_DO_NOT_SEND" not in captured_prompts[0]
    assert "PREVIOUS_POLICY_SECRET" not in captured_prompts[0]
    assert "PREVIOUS_RESULT_SECRET" not in captured_prompts[0]
    assert result.metadata["data_access_prompt_projection"] == {
        "status": "filtered",
        "rule_count": 1,
        "removed_table_count": 0,
        "removed_column_count": 1,
        "related_context_restricted": True,
    }
    # The policy denial is captured as a product-improvement signal too, so we
    # can track policy pressure without touching schema names.
    from sql_assistant.platform.models import ProductSignal, ProductSignalType

    signals = (
        session.query(ProductSignal)
        .filter_by(signal_type=ProductSignalType.POLICY_DENIAL)
        .all()
    )
    assert len(signals) == 1
    assert signals[0].payload_json == {
        "surface": "chat_pipeline",
        "rule_count": 1,
        "violation_count": 1,
    }


def test_pipeline_policy_allows_workspace_owner(
    session: Session,
    tmp_path: Path,
) -> None:
    settings = Settings(fernet_key="test-fernet-key", visualization_planner_enabled=False)
    env = _build_policy_pipeline_env(session, tmp_path, settings)

    result = run_sql_pipeline_skeleton(
        question="List countries",
        llm_connection=env["llm_connection"],
        database_connection=env["database_connection"],
        settings=settings,
        platform_session=session,
        user=env["owner"],
        send_llm_chat=_policy_fake_send_chat,
    )

    assert result.metadata["query_pipeline_status"] == "answered"
    assert result.metadata["sql_execution_status"] == "succeeded"
    policy_metadata = result.metadata["data_access_policy"]
    assert isinstance(policy_metadata, dict)
    assert policy_metadata["status"] == "allowed"
    assert policy_metadata["bypass_reason"] == "workspace_manager"


def test_referential_followup_prompt_contains_previous_result_values(
    tmp_path: Path,
    session: Session,
) -> None:
    """Turn 1 answers with actual values; turn 2's generation prompt carries them.

    The deterministic fast path renders the real result values (in Turkish for a
    Turkish question), the values are persisted in the assistant message metadata,
    and the next turn's SQL-generation prompt receives them via the conversation
    ``result_preview`` — so a referential follow-up ("bu film...") can resolve the
    entity instead of inventing an identifier.
    """

    settings = Settings(fernet_key="test-fernet-key", visualization_planner_enabled=False)
    target_database_path = tmp_path / "films.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(
            text(
                """
                CREATE TABLE films (
                    film_id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    rentals INTEGER NOT NULL
                )
                """
            )
        )
        connection.execute(
            text(
                "INSERT INTO films (film_id, title, rentals) "
                "VALUES (42, 'BUCKET BROTHERHOOD', 34), (7, 'ACE GOLDFINGER', 12)"
            )
        )

    user = create_user(session, email="ref@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ref Analytics")
    workspace.llm_result_sharing_enabled = True
    assert workspace.response_language == ResponseLanguage.AUTO
    chat_session = create_chat_session(session, workspace=workspace, user=user, title="Ref")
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
        name="Films SQLite",
        provider_type=DatabaseProviderType.SQLITE,
        database_name=str(target_database_path),
    )
    seen_prompts: list[str] = []

    def fake_send_chat(
        _connection: LLMProviderConnection,
        _settings: Settings,
        request: LLMChatRequest,
    ) -> LLMChatResult:
        seen_prompts.append(request.messages[1].content)
        if "bu filmin" in request.messages[1].content:
            return LLMChatResult(
                content=(
                    '{"sql":"SELECT film_id FROM films WHERE film_id = 42",'
                    '"confidence":0.9,"explanation":"Seçilen filmin kimliğini getirir."}'
                )
            )
        return LLMChatResult(
            content=(
                '{"sql":"SELECT film_id, title FROM films ORDER BY rentals DESC, '
                'film_id LIMIT 1","confidence":0.9,'
                '"explanation":"En çok kiralanan filmi bulur."}'
            )
        )

    first_question = "En çok kiralanan film hangisi?"
    first_result = run_sql_pipeline_skeleton(
        question=first_question,
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        send_llm_chat=fake_send_chat,
    )

    # Turn 1: the fast path answers in Turkish WITH the actual values.
    assert first_result.metadata["query_pipeline_status"] == "answered"
    assert first_result.metadata["answer_synthesis_status"] == "deterministic"
    assert "BUCKET BROTHERHOOD" in first_result.assistant_content
    assert "42" in first_result.assistant_content
    assert first_result.assistant_content.startswith("Sonuç")

    # Persist the turn as the chat route does (public metadata keeps the rows).
    user_message = create_chat_message(session, user, workspace, chat_session, first_question)
    assistant_message = create_chat_message(
        session,
        user,
        workspace,
        chat_session,
        first_result.assistant_content,
        role=ChatMessageRole.ASSISTANT,
        metadata=build_public_chat_query_metadata(first_result.metadata),
    )

    second_result = run_sql_pipeline_skeleton(
        question="Peki bu filmin film_id değeri nedir?",
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=user,
        chat_session=chat_session,
        conversation_messages=[user_message, assistant_message],
        send_llm_chat=fake_send_chat,
    )

    # Turn 2's rendered SQL-generation prompt contains the previous values, so
    # the referent is resolvable from context.
    followup_generation_prompt = seen_prompts[-1]
    assert "result_preview" in followup_generation_prompt
    assert "BUCKET BROTHERHOOD" in followup_generation_prompt
    assert second_result.metadata["query_pipeline_status"] == "answered"
    assert "42" in second_result.assistant_content


def test_serialize_schema_context_qualifies_non_default_schema_tables() -> None:
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="salesorderheader",
                schema_name="sales",
                columns=[
                    DatabaseColumnMetadata(
                        name="customerid", data_type="integer", is_nullable=False
                    )
                ],
                foreign_keys=[
                    DatabaseForeignKeyMetadata(
                        constrained_columns=["customerid"],
                        referred_table="customer",
                        referred_columns=["customerid"],
                        referred_schema="person",
                    )
                ],
            ),
            DatabaseTableMetadata(
                name="customer",
                schema_name="person",
                columns=[
                    DatabaseColumnMetadata(
                        name="customerid", data_type="integer", is_nullable=False
                    )
                ],
            ),
            DatabaseTableMetadata(
                name="migrations",
                columns=[
                    DatabaseColumnMetadata(name="version", data_type="text", is_nullable=False)
                ],
            ),
        ]
    )

    payload = json.loads(query_schema_context_service.serialize_schema_context(schema))

    # Tables outside the default schema are named the way the generated SQL must
    # address them; the default-schema table stays bare (no `public.` noise).
    qualified_names = [
        "sales.salesorderheader",
        "person.customer",
        "migrations",
    ]
    assert [table["name"] for table in payload["tables"]] == qualified_names
    assert [table["name"] for table in payload["available_tables"]] == qualified_names
    assert payload["selection"]["selected_tables"] == qualified_names
    assert payload["tables"][0]["foreign_keys"][0]["referred_table"] == "person.customer"
    assert payload["available_tables"][0]["foreign_key_tables"] == ["person.customer"]


def test_result_coverage_counts_rows_in_a_named_schema(
    tmp_path: Path,
    session: Session,
) -> None:
    """Coverage still matches tables and counts rows when the schema is qualified."""

    settings = Settings(fernet_key="test-fernet-key")
    target_database_path = tmp_path / "coverage-multi-schema.db"
    target_engine = create_engine(f"sqlite:///{target_database_path}")
    with target_engine.begin() as connection:
        connection.execute(text("CREATE TABLE staff (staff_id INTEGER PRIMARY KEY, name TEXT)"))
        connection.execute(
            text("CREATE TABLE rental (rental_id INTEGER PRIMARY KEY, staff_id INTEGER)")
        )
        connection.execute(text("INSERT INTO staff (staff_id, name) VALUES (1, 'Ada')"))
        connection.execute(text("INSERT INTO staff (staff_id, name) VALUES (2, 'Grace')"))
        connection.execute(text("INSERT INTO staff (staff_id, name) VALUES (3, 'Linus')"))
        connection.execute(text("INSERT INTO rental (rental_id, staff_id) VALUES (10, 1)"))
        connection.execute(text("INSERT INTO rental (rental_id, staff_id) VALUES (11, 2)"))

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
    # SQLite addresses its own database as `main`, so this is a real qualified
    # schema whose COUNT(*) probe has to execute against a qualified table.
    schema = DatabaseSchemaMetadata(
        tables=[
            DatabaseTableMetadata(
                name="staff",
                schema_name="main",
                primary_key_columns=["staff_id"],
            ),
            DatabaseTableMetadata(
                name="rental",
                schema_name="main",
                primary_key_columns=["rental_id"],
                foreign_keys=[
                    DatabaseForeignKeyMetadata(
                        constrained_columns=["staff_id"],
                        referred_table="staff",
                        referred_columns=["staff_id"],
                        referred_schema="main",
                    )
                ],
            ),
        ]
    )

    coverage = query_pipeline_service.evaluate_result_coverage(
        question="Her personelin kiralama sayısını göster",
        sql="SELECT staff_id, COUNT(*) AS rental_count FROM main.rental GROUP BY staff_id",
        schema=schema,
        database_connection=database_connection,
        settings=settings,
        dialect="sqlite",
        execution_metadata={
            "columns": ["staff_id", "rental_count"],
            "row_count": 2,
            "row_limit": 20,
        },
    )

    assert coverage["status"] == "warning"
    assert coverage["candidate_tables"] == ["main.staff"]
    assert coverage["table_counts"] == {"main.staff": 3}
