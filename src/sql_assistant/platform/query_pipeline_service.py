from __future__ import annotations

import json
from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter
from typing import cast

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.providers import LLMChatRequest, LLMMessage, LLMUsageMetadata
from sql_assistant.platform.conversation_context_service import (
    DEFAULT_CONVERSATION_CONTEXT_MESSAGE_LIMIT,
    build_recent_conversation_context,
    serialize_conversation_context,
)
from sql_assistant.platform.database_metadata_service import (
    DatabaseRoutinesMetadata,
    DatabaseSchemaMetadata,
    try_discover_database_routines,
    try_discover_database_schema,
)
from sql_assistant.platform.llm_judge_service import (
    LLMJudgeChatSender,
    LLMJudgeContext,
    LLMJudgeResult,
    run_llm_judge,
    serialize_llm_judge_metadata,
)
from sql_assistant.platform.models import (
    ChatMessage,
    ChatSession,
    DatabaseConnection,
    DatabaseProviderType,
    LLMProviderConnection,
    UsageEventStatus,
    UsageOperationType,
    User,
)
from sql_assistant.platform.quality_judge_service import (
    evaluate_deterministic_quality,
    serialize_quality_judge_metadata,
)
from sql_assistant.platform.query_execution_service import (
    ReadOnlyQueryExecutionError,
    execute_readonly_query,
)
from sql_assistant.platform.query_memory_retrieval_service import (
    QueryMemoryRetrievalResult,
    retrieve_approved_query_memories,
)
from sql_assistant.platform.query_safety_service import (
    evaluate_generated_sql_safety,
    serialize_query_safety_metadata,
)
from sql_assistant.platform.routine_snapshot_service import (
    create_database_routine_snapshot,
    deserialize_database_routines_metadata,
    get_latest_database_routine_snapshot,
)
from sql_assistant.platform.schema_snapshot_service import (
    create_database_schema_snapshot,
    deserialize_database_schema_metadata,
    get_latest_database_schema_snapshot,
)
from sql_assistant.platform.usage_event_service import create_usage_event
from sql_assistant.platform.visualization_service import (
    VisualizationPlan,
    VisualizationPlannerContext,
    run_visualization_planner,
    skipped_visualization_plan,
)
from sql_assistant.prompts import PromptName, render_prompt
from sql_assistant.sql.validator import validate_readonly_sql

SQL_GENERATION_SYSTEM_PROMPT = (
    "Return only a JSON object with sql, confidence, and explanation fields."
)
ANSWER_SYNTHESIS_SYSTEM_PROMPT = (
    "Answer concisely using only the provided SQL result and execution metadata."
)


@dataclass(frozen=True)
class SQLGenerationDraft:
    """Structured SQL generation fields returned by an LLM."""

    sql: str | None
    confidence: float | None
    explanation: str


@dataclass(frozen=True)
class QueryPipelineSkeletonResult:
    """Non-executing SQL pipeline result for a chat question."""

    assistant_content: str
    metadata: dict[str, object]


LLMChatSender = LLMJudgeChatSender
DEFAULT_QUERY_ROW_LIMIT = 100
DEFAULT_QUERY_TIMEOUT_SECONDS = 10


def run_sql_pipeline_skeleton(
    *,
    question: str,
    llm_connection: LLMProviderConnection,
    database_connection: DatabaseConnection,
    settings: Settings,
    platform_session: Session | None = None,
    user: User | None = None,
    chat_session: ChatSession | None = None,
    conversation_messages: list[ChatMessage] | None = None,
    send_llm_chat: LLMChatSender = send_chat_request,
) -> QueryPipelineSkeletonResult:
    """Generate, validate, and safely execute bounded read-only SQL."""

    schema_source = "live"
    routine_source = "live"
    schema_hash: str | None = None
    routine_hash: str | None = None
    schema: DatabaseSchemaMetadata | None = None
    routines: DatabaseRoutinesMetadata | None = None
    schema_error: str | None = None
    routine_error: str | None = None
    if platform_session is not None:
        snapshot = get_latest_database_schema_snapshot(
            platform_session,
            database_connection.workspace,
            database_connection,
        )
        if snapshot is not None:
            schema = deserialize_database_schema_metadata(snapshot.schema_json)
            schema_hash = snapshot.schema_hash
            schema_source = "snapshot"
        routine_snapshot = get_latest_database_routine_snapshot(
            platform_session,
            database_connection.workspace,
            database_connection,
        )
        if routine_snapshot is not None:
            routines = deserialize_database_routines_metadata(routine_snapshot.routines_json)
            routine_hash = routine_snapshot.routine_hash
            routine_source = "snapshot"

    if schema is None:
        schema, schema_error = try_discover_database_schema(database_connection, settings)
        if schema is not None and platform_session is not None:
            snapshot = create_database_schema_snapshot(
                platform_session,
                database_connection.workspace,
                database_connection,
                schema,
            )
            schema_hash = snapshot.schema_hash

    if routines is None:
        routines, routine_error = try_discover_database_routines(database_connection, settings)
        if routines is not None and platform_session is not None:
            routine_snapshot = create_database_routine_snapshot(
                platform_session,
                database_connection.workspace,
                database_connection,
                routines,
            )
            routine_hash = routine_snapshot.routine_hash
    base_metadata = _base_metadata(
        database_connection,
        schema_error,
        routine_error,
        schema_source=schema_source,
        schema_hash=schema_hash,
        routine_source=routine_source,
        routine_hash=routine_hash,
    )

    if schema is None:
        return QueryPipelineSkeletonResult(
            assistant_content="I could not inspect the selected database schema yet.",
            metadata={
                **base_metadata,
                "query_pipeline_status": "metadata_failed",
            },
        )

    schema_context = serialize_schema_context(schema)
    if schema_hash is None:
        base_metadata["schema_hash"] = hash_text(schema_context)
        schema_hash = str(base_metadata["schema_hash"])
    if routine_hash is None and routines is not None:
        base_metadata["routine_hash"] = hash_text(serialize_routine_context(routines))
    memory_retrieval = _retrieve_memory_context(
        platform_session,
        database_connection,
        question,
        settings,
        user=user,
        chat_session=chat_session,
        schema_hash=schema_hash,
    )
    base_metadata["memory_retrieval"] = serialize_memory_retrieval_metadata(memory_retrieval)
    conversation_context = build_recent_conversation_context(conversation_messages or [])
    base_metadata["conversation_context"] = serialize_conversation_context_metadata(
        conversation_context
    )
    memory_context = serialize_memory_context(memory_retrieval)
    conversation_context_text = serialize_conversation_context(conversation_context)
    prompt = render_sql_generation_prompt(
        question=question,
        database_connection=database_connection,
        schema=schema,
        routines=routines,
        memory_context=memory_context,
        conversation_context=conversation_context_text,
    )

    sql_generation_started_at = perf_counter()
    try:
        llm_result = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=[
                    LLMMessage(role="system", content=SQL_GENERATION_SYSTEM_PROMPT),
                    LLMMessage(role="user", content=prompt),
                ],
                temperature=0,
                response_format="json",
            ),
        )
    except LLMClientError as error:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.SQL_GENERATION,
            status=UsageEventStatus.FAILED,
            started_at=sql_generation_started_at,
            error_code=error.__class__.__name__,
        )
        return QueryPipelineSkeletonResult(
            assistant_content="I could not generate SQL for this question yet.",
            metadata={
                **base_metadata,
                "query_pipeline_status": "llm_failed",
                "llm_error": error.__class__.__name__,
            },
        )
    _record_llm_usage_event(
        platform_session=platform_session,
        user=user,
        chat_session=chat_session,
        llm_connection=llm_connection,
        database_connection=database_connection,
        operation_type=UsageOperationType.SQL_GENERATION,
        status=UsageEventStatus.SUCCEEDED,
        started_at=sql_generation_started_at,
        usage=llm_result.usage,
    )

    try:
        draft = parse_sql_generation_response(llm_result.content)
    except ValueError as error:
        return QueryPipelineSkeletonResult(
            assistant_content="I could not parse the SQL generation response.",
            metadata={
                **base_metadata,
                "query_pipeline_status": "parse_failed",
                "parse_error": str(error),
            },
        )

    if draft.sql is None:
        return QueryPipelineSkeletonResult(
            assistant_content=draft.explanation,
            metadata={
                **base_metadata,
                "query_pipeline_status": "no_sql",
                "sql_generation": {
                    "sql": None,
                    "confidence": draft.confidence,
                    "explanation": draft.explanation,
                },
            },
        )

    dialect = get_sqlglot_dialect(database_connection.provider_type)
    validation = validate_readonly_sql(draft.sql, dialect=dialect)
    sql_hash = hash_sql(draft.sql)
    if not validation.is_valid:
        query_safety = evaluate_generated_sql_safety(
            sql=draft.sql,
            dialect=dialect,
            schema=schema,
            validation_passed=False,
        )
        quality_judge = evaluate_deterministic_quality(
            question=question,
            sql=draft.sql,
            validation_passed=False,
            query_safety=query_safety,
            execution_status="not_started",
            memory_retrieval=memory_retrieval,
        )
        return QueryPipelineSkeletonResult(
            assistant_content=draft.explanation,
            metadata={
                **base_metadata,
                "query_pipeline_status": "validation_failed",
                "sql_generation": {
                    "sql": draft.sql,
                    "sql_hash": sql_hash,
                    "confidence": draft.confidence,
                    "explanation": draft.explanation,
                },
                "sql_validation": {
                    "is_valid": False,
                    "errors": validation.errors,
                },
                "query_safety": serialize_query_safety_metadata(query_safety),
                "quality_judge": serialize_quality_judge_metadata(quality_judge),
                "sql_execution_status": "not_started",
            },
        )

    query_safety = evaluate_generated_sql_safety(
        sql=draft.sql,
        dialect=dialect,
        schema=schema,
        validation_passed=True,
    )
    try:
        execution = execute_readonly_query(
            database_connection,
            settings,
            draft.sql,
            dialect=dialect,
            row_limit=DEFAULT_QUERY_ROW_LIMIT,
            timeout_seconds=DEFAULT_QUERY_TIMEOUT_SECONDS,
        )
    except ReadOnlyQueryExecutionError as error:
        quality_judge = evaluate_deterministic_quality(
            question=question,
            sql=draft.sql,
            validation_passed=True,
            query_safety=query_safety,
            execution_status="failed",
            memory_retrieval=memory_retrieval,
        )
        return QueryPipelineSkeletonResult(
            assistant_content=draft.explanation,
            metadata={
                **base_metadata,
                "query_pipeline_status": "execution_failed",
                "sql_generation": {
                    "sql": draft.sql,
                    "sql_hash": sql_hash,
                    "confidence": draft.confidence,
                    "explanation": draft.explanation,
                },
                "sql_validation": {
                    "is_valid": True,
                    "errors": [],
                },
                "query_safety": serialize_query_safety_metadata(query_safety),
                "quality_judge": serialize_quality_judge_metadata(quality_judge),
                "sql_execution_status": "failed",
                "sql_execution_error": error.__class__.__name__,
            },
        )

    execution_metadata = {
        "columns": execution.columns,
        "rows": execution.rows,
        "row_count": execution.row_count,
        "row_limit": execution.row_limit,
        "duration_ms": execution.duration_ms,
        "timeout_seconds": execution.timeout_seconds,
        "timeout_enforced": execution.timeout_enforced,
    }
    answer_prompt = render_answer_synthesis_prompt(
        question=question,
        sql=draft.sql,
        execution_metadata=execution_metadata,
    )
    answer_synthesis_started_at = perf_counter()
    try:
        answer_result = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=[
                    LLMMessage(role="system", content=ANSWER_SYNTHESIS_SYSTEM_PROMPT),
                    LLMMessage(role="user", content=answer_prompt),
                ],
                temperature=0,
                max_tokens=500,
            ),
        )
    except LLMClientError as error:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.ANSWER_SYNTHESIS,
            status=UsageEventStatus.FAILED,
            started_at=answer_synthesis_started_at,
            error_code=error.__class__.__name__,
        )
        visualization_plan = skipped_visualization_plan(
            "Answer synthesis failed; visualization planner was skipped."
        )
        quality_judge = evaluate_deterministic_quality(
            question=question,
            sql=draft.sql,
            validation_passed=True,
            query_safety=query_safety,
            execution_status="succeeded",
            execution_metadata=execution_metadata,
            answer_synthesis_status="failed",
            memory_retrieval=memory_retrieval,
        )
        return QueryPipelineSkeletonResult(
            assistant_content=draft.explanation,
            metadata={
                **base_metadata,
                "query_pipeline_status": "answer_synthesis_failed",
                "sql_generation": {
                    "sql": draft.sql,
                    "sql_hash": sql_hash,
                    "confidence": draft.confidence,
                    "explanation": draft.explanation,
                },
                "sql_validation": {
                    "is_valid": True,
                    "errors": [],
                },
                "query_safety": serialize_query_safety_metadata(query_safety),
                "quality_judge": serialize_quality_judge_metadata(quality_judge),
                "visualization": visualization_plan.to_dict(),
                "sql_execution_status": "succeeded",
                "sql_execution": execution_metadata,
                "answer_synthesis_status": "failed",
                "answer_synthesis_error": error.__class__.__name__,
            },
        )
    _record_llm_usage_event(
        platform_session=platform_session,
        user=user,
        chat_session=chat_session,
        llm_connection=llm_connection,
        database_connection=database_connection,
        operation_type=UsageOperationType.ANSWER_SYNTHESIS,
        status=UsageEventStatus.SUCCEEDED,
        started_at=answer_synthesis_started_at,
        usage=answer_result.usage,
    )

    answer_content = answer_result.content.strip()
    if not answer_content:
        answer_content = draft.explanation
    quality_judge = evaluate_deterministic_quality(
        question=question,
        sql=draft.sql,
        validation_passed=True,
        query_safety=query_safety,
        execution_status="succeeded",
        execution_metadata=execution_metadata,
        answer_synthesis_status="succeeded",
        memory_retrieval=memory_retrieval,
    )
    serialized_query_safety = serialize_query_safety_metadata(query_safety)
    serialized_quality_judge = serialize_quality_judge_metadata(quality_judge)
    llm_judge_started_at = perf_counter()
    llm_judge = run_llm_judge(
        context=LLMJudgeContext(
            question=question,
            generated_sql=draft.sql,
            sql_generation_metadata={
                "confidence": draft.confidence,
                "explanation": draft.explanation,
            },
            schema_context=schema_context,
            execution_metadata=execution_metadata,
            result_rows=execution.rows,
            answer=answer_content,
            memory_context=memory_context,
            deterministic_context={
                "query_safety": serialized_query_safety,
                "quality_judge": serialized_quality_judge,
            },
            conversation_context=conversation_context_text,
        ),
        llm_connection=llm_connection,
        settings=settings,
        send_llm_chat=send_llm_chat,
    )
    if settings.llm_judge_enabled:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.LLM_JUDGE,
            status=_llm_judge_usage_status(llm_judge.status),
            started_at=llm_judge_started_at,
            usage=llm_judge.usage,
            error_code=_llm_judge_usage_error_code(llm_judge),
        )

    visualization_planner_started_at = perf_counter()
    visualization_plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question=question,
            sql_summary=draft.explanation,
            columns=execution.columns,
            rows=execution.rows,
        ),
        llm_connection=llm_connection,
        settings=settings,
        send_llm_chat=send_llm_chat,
    )
    if settings.visualization_planner_enabled and settings.visualization_planner_llm_enabled:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.VISUALIZATION_PLANNER,
            status=_visualization_planner_usage_status(visualization_plan),
            started_at=visualization_planner_started_at,
            usage=visualization_plan.usage,
            error_code=_visualization_planner_usage_error_code(visualization_plan),
        )

    return QueryPipelineSkeletonResult(
        assistant_content=answer_content,
        metadata={
            **base_metadata,
            "query_pipeline_status": "answered",
            "sql_generation": {
                "sql": draft.sql,
                "sql_hash": sql_hash,
                "confidence": draft.confidence,
                "explanation": draft.explanation,
            },
            "sql_validation": {
                "is_valid": True,
                "errors": [],
            },
            "query_safety": serialized_query_safety,
            "quality_judge": serialized_quality_judge,
            "llm_judge": serialize_llm_judge_metadata(llm_judge),
            "visualization": visualization_plan.to_dict(),
            "sql_execution_status": "succeeded",
            "sql_execution": execution_metadata,
            "answer_synthesis_status": "succeeded",
        },
    )


def render_sql_generation_prompt(
    *,
    question: str,
    database_connection: DatabaseConnection,
    schema: DatabaseSchemaMetadata,
    routines: DatabaseRoutinesMetadata | None,
    memory_context: str = "none",
    conversation_context: str = "none",
) -> str:
    """Render the SQL generation prompt with compact metadata context."""

    return render_prompt(
        PromptName.SQL_GENERATION,
        {
            "question": question,
            "dialect": database_connection.provider_type.value,
            "schema_context": serialize_schema_context(schema),
            "routine_context": serialize_routine_context(routines),
            "memory_context": memory_context,
            "conversation_context": conversation_context,
        },
    )


def serialize_memory_context(memory_retrieval: QueryMemoryRetrievalResult) -> str:
    """Serialize approved query memories for SQL generation prompt context."""

    prompt_matches = [
        match
        for match in memory_retrieval.matches
        if match.schema_hash_matches is not False
    ]
    if not prompt_matches:
        return "none"
    return json.dumps(
        {
            "examples": [
                {
                    "memory_id": str(match.candidate.id),
                    "similarity_score": match.score,
                    "is_strong_match": match.score
                    >= memory_retrieval.strong_similarity,
                    "question": match.candidate.question,
                    "approved_sql": match.candidate.sql,
                    "explanation": match.candidate.generation_metadata_json.get(
                        "explanation"
                    ),
                    "schema_hash": match.candidate.schema_hash,
                    "schema_hash_matches": match.schema_hash_matches,
                    "dialect": match.candidate.database_provider_type.value,
                }
                for match in prompt_matches
            ],
            "instruction": "Use these as examples only. Generate fresh SQL and validate it.",
        },
        sort_keys=True,
    )


def serialize_memory_retrieval_metadata(
    memory_retrieval: QueryMemoryRetrievalResult,
) -> dict[str, object]:
    """Serialize memory retrieval metadata for assistant message storage."""

    return {
        "status": memory_retrieval.status,
        "backend": memory_retrieval.backend,
        "top_k": memory_retrieval.top_k,
        "min_similarity": memory_retrieval.min_similarity,
        "strong_similarity": memory_retrieval.strong_similarity,
        "matched_memory_ids": [
            str(match.candidate.id) for match in memory_retrieval.matches
        ],
        "matches": [
            {
                "id": str(match.candidate.id),
                "score": match.score,
                "schema_hash": match.candidate.schema_hash,
                "schema_hash_matches": match.schema_hash_matches,
            }
            for match in memory_retrieval.matches
        ],
        "fallback_reason": memory_retrieval.fallback_reason,
    }


def serialize_conversation_context_metadata(
    conversation_context: list[dict[str, object]],
) -> dict[str, object]:
    """Serialize conversation-context usage metadata for assistant message storage."""

    return {
        "status": "used" if conversation_context else "empty",
        "message_count": len(conversation_context),
        "max_messages": DEFAULT_CONVERSATION_CONTEXT_MESSAGE_LIMIT,
    }


def render_answer_synthesis_prompt(
    *,
    question: str,
    sql: str,
    execution_metadata: dict[str, object],
) -> str:
    """Render the answer synthesis prompt from a SQL result."""

    return render_prompt(
        PromptName.ANSWER_SYNTHESIS,
        {
            "question": question,
            "sql": sql,
            "result_context": serialize_result_context(execution_metadata),
            "execution_context": serialize_execution_context(execution_metadata),
        },
    )


def parse_sql_generation_response(content: str) -> SQLGenerationDraft:
    """Parse the LLM SQL-generation JSON response."""

    try:
        payload = json.loads(_strip_json_fence(content))
    except json.JSONDecodeError as error:
        raise ValueError("Response was not valid JSON.") from error

    if not isinstance(payload, dict):
        raise ValueError("Response JSON must be an object.")

    sql_value = payload.get("sql")
    if sql_value is not None and not isinstance(sql_value, str):
        raise ValueError("Field 'sql' must be a string or null.")

    confidence = _optional_float(payload.get("confidence"))
    explanation_value = payload.get("explanation")
    explanation = explanation_value if isinstance(explanation_value, str) else ""
    if not explanation:
        explanation = "SQL generation completed without an explanation."

    return SQLGenerationDraft(
        sql=sql_value.strip() if isinstance(sql_value, str) and sql_value.strip() else None,
        confidence=confidence,
        explanation=explanation.strip(),
    )


def serialize_schema_context(schema: DatabaseSchemaMetadata) -> str:
    """Serialize discovered table metadata for prompt context."""

    tables = [
        {
            "name": table.name,
            "columns": [
                {
                    "name": column.name,
                    "type": column.data_type,
                    "nullable": column.is_nullable,
                }
                for column in table.columns
            ],
            "primary_key_columns": table.primary_key_columns,
            "foreign_keys": [
                {
                    "columns": foreign_key.constrained_columns,
                    "referred_table": foreign_key.referred_table,
                    "referred_columns": foreign_key.referred_columns,
                }
                for foreign_key in table.foreign_keys
            ],
        }
        for table in schema.tables
    ]
    return json.dumps({"tables": tables}, sort_keys=True)


def serialize_routine_context(routines: DatabaseRoutinesMetadata | None) -> str:
    """Serialize discovered routine metadata for prompt context."""

    if routines is None:
        return "none"
    routine_payload = [
        {
            "schema": routine.schema_name,
            "name": routine.name,
            "type": routine.routine_type,
            "return_type": routine.return_type,
            "parameters": [
                {
                    "name": parameter.name,
                    "type": parameter.data_type,
                    "mode": parameter.mode,
                }
                for parameter in routine.parameters
            ],
        }
        for routine in routines.routines
    ]
    return json.dumps({"routines": routine_payload}, sort_keys=True)


def serialize_result_context(execution_metadata: dict[str, object]) -> str:
    """Serialize bounded result rows for answer synthesis."""

    return json.dumps(
        {
            "columns": execution_metadata.get("columns", []),
            "rows": execution_metadata.get("rows", []),
            "row_count": execution_metadata.get("row_count", 0),
        },
        sort_keys=True,
    )


def serialize_execution_context(execution_metadata: dict[str, object]) -> str:
    """Serialize non-row execution metadata for answer synthesis."""

    return json.dumps(
        {
            "row_count": execution_metadata.get("row_count", 0),
            "row_limit": execution_metadata.get("row_limit"),
            "duration_ms": execution_metadata.get("duration_ms"),
            "timeout_seconds": execution_metadata.get("timeout_seconds"),
            "timeout_enforced": execution_metadata.get("timeout_enforced"),
        },
        sort_keys=True,
    )


def get_sqlglot_dialect(provider_type: DatabaseProviderType) -> str:
    """Map stored database provider types to sqlglot dialect names."""

    if provider_type == DatabaseProviderType.POSTGRESQL:
        return "postgres"
    if provider_type == DatabaseProviderType.MYSQL:
        return "mysql"
    if provider_type == DatabaseProviderType.MSSQL:
        return "tsql"
    if provider_type == DatabaseProviderType.SQLITE:
        return "sqlite"


def hash_sql(sql: str) -> str:
    """Return a stable hash for audit-safe SQL references."""

    return hash_text(sql)


def hash_text(value: str) -> str:
    """Return a stable SHA-256 hash for audit-safe text references."""

    return sha256(value.encode("utf-8")).hexdigest()


def _base_metadata(
    database_connection: DatabaseConnection,
    schema_error: str | None,
    routine_error: str | None,
    *,
    schema_source: str,
    schema_hash: str | None,
    routine_source: str,
    routine_hash: str | None,
) -> dict[str, object]:
    return {
        "database_provider_type": database_connection.provider_type.value,
        "schema_discovery_status": "failed" if schema_error else "loaded",
        "schema_source": schema_source,
        "schema_hash": schema_hash,
        "routine_discovery_status": "failed" if routine_error else "loaded",
        "routine_source": routine_source,
        "routine_hash": routine_hash,
        "schema_error": schema_error,
        "routine_error": routine_error,
        "sql_execution_status": "not_started",
    }


def _record_llm_usage_event(
    *,
    platform_session: Session | None,
    user: User | None,
    chat_session: ChatSession | None,
    llm_connection: LLMProviderConnection,
    database_connection: DatabaseConnection,
    operation_type: UsageOperationType,
    status: UsageEventStatus,
    started_at: float,
    usage: LLMUsageMetadata | None = None,
    error_code: str | None = None,
) -> None:
    """Record a secretless LLM usage event when platform persistence is available."""

    if platform_session is None:
        return
    create_usage_event(
        platform_session,
        workspace=database_connection.workspace,
        user=user,
        chat_session=chat_session,
        llm_provider_connection=llm_connection,
        database_connection=database_connection,
        model=llm_connection.default_model,
        operation_type=operation_type,
        input_tokens=usage.input_tokens if usage is not None else None,
        output_tokens=usage.output_tokens if usage is not None else None,
        total_tokens=usage.total_tokens if usage is not None else None,
        duration_ms=max(round((perf_counter() - started_at) * 1000), 0),
        status=status,
        error_code=error_code,
        metadata={"provider_type": llm_connection.provider_type.value},
    )


def _llm_judge_usage_status(status: str) -> UsageEventStatus:
    if status == "error":
        return UsageEventStatus.FAILED
    return UsageEventStatus.SUCCEEDED


def _llm_judge_usage_error_code(result: LLMJudgeResult) -> str | None:
    if result.provider_error_code is not None:
        return result.provider_error_code
    if result.status == "error":
        return "llm_judge_error"
    return None


def _visualization_planner_usage_status(plan: VisualizationPlan) -> UsageEventStatus:
    if _visualization_planner_usage_error_code(plan) is not None:
        return UsageEventStatus.FAILED
    return UsageEventStatus.SUCCEEDED


def _visualization_planner_usage_error_code(plan: VisualizationPlan) -> str | None:
    if plan.provider_error_code is not None:
        return plan.provider_error_code
    if plan.fallback_reason is None:
        return None
    if plan.fallback_reason.startswith("Planner response"):
        return "visualization_planner_validation_error"
    if "provider request failed" in plan.fallback_reason:
        return "visualization_planner_provider_error"
    return None


def _record_embedding_usage_event(
    *,
    platform_session: Session,
    database_connection: DatabaseConnection,
    user: User | None,
    chat_session: ChatSession | None,
    settings: Settings,
    started_at: float,
    retrieval: QueryMemoryRetrievalResult,
) -> None:
    """Record query-memory embedding attempts without storing prompt text."""

    status = _embedding_usage_status(retrieval.status)
    if status is None:
        return
    create_usage_event(
        platform_session,
        workspace=database_connection.workspace,
        user=user,
        chat_session=chat_session,
        database_connection=database_connection,
        model=_embedding_usage_model(settings),
        operation_type=UsageOperationType.EMBEDDING,
        duration_ms=max(round((perf_counter() - started_at) * 1000), 0),
        status=status,
        error_code=_embedding_usage_error_code(retrieval),
        metadata={
            "provider_type": settings.embedding_provider_type,
            "backend": retrieval.backend,
            "retrieval_status": retrieval.status,
            "retrieval_fallback_reason": retrieval.fallback_reason,
            "scope": "query_memory_retrieval",
        },
    )


def _embedding_usage_status(status: str) -> UsageEventStatus | None:
    if status == "no_embedding":
        return None
    if status in {"used", "no_match"}:
        return UsageEventStatus.SUCCEEDED
    if status == "not_configured":
        return UsageEventStatus.SKIPPED
    return UsageEventStatus.FAILED


def _embedding_usage_error_code(retrieval: QueryMemoryRetrievalResult) -> str | None:
    if retrieval.status in {"used", "no_match"}:
        return None
    return retrieval.fallback_reason or retrieval.status


def _embedding_usage_model(settings: Settings) -> str | None:
    if settings.embedding_provider_type == "fake":
        return "fake-deterministic"
    if settings.embedding_provider_type is None:
        return None
    return settings.embedding_model


def _retrieve_memory_context(
    platform_session: Session | None,
    database_connection: DatabaseConnection,
    question: str,
    settings: Settings,
    *,
    user: User | None,
    chat_session: ChatSession | None,
    schema_hash: str | None,
) -> QueryMemoryRetrievalResult:
    if platform_session is None:
        return QueryMemoryRetrievalResult(
            status="not_configured",
            matches=[],
            top_k=settings.query_memory_top_k,
            min_similarity=settings.query_memory_min_similarity,
            strong_similarity=settings.query_memory_strong_similarity,
            fallback_reason="platform_session_missing",
            backend="none",
        )
    started_at = perf_counter()
    try:
        result = retrieve_approved_query_memories(
            platform_session,
            database_connection.workspace,
            database_connection,
            question,
            settings,
            schema_hash=schema_hash,
        )
        _record_embedding_usage_event(
            platform_session=platform_session,
            database_connection=database_connection,
            user=user,
            chat_session=chat_session,
            settings=settings,
            started_at=started_at,
            retrieval=result,
        )
        return result
    except Exception:
        result = QueryMemoryRetrievalResult(
            status="failed",
            matches=[],
            top_k=settings.query_memory_top_k,
            min_similarity=settings.query_memory_min_similarity,
            strong_similarity=settings.query_memory_strong_similarity,
            fallback_reason="retrieval_failed",
            backend="none",
        )
        _record_embedding_usage_event(
            platform_session=platform_session,
            database_connection=database_connection,
            user=user,
            chat_session=chat_session,
            settings=settings,
            started_at=started_at,
            retrieval=result,
        )
        return result


def _strip_json_fence(content: str) -> str:
    stripped = content.strip()
    if not stripped.startswith("```"):
        return stripped
    lines = stripped.splitlines()
    if len(lines) >= 3 and lines[-1].strip() == "```":
        return "\n".join(lines[1:-1]).strip()
    return stripped


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return cast(float | None, None)
