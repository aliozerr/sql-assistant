from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter
from typing import cast

import sqlglot
from sqlalchemy.orm import Session
from sqlglot import expressions as exp
from sqlglot.errors import ParseError

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.providers import LLMChatRequest, LLMMessage, LLMUsageMetadata
from sql_assistant.platform.conversation_context_service import (
    DEFAULT_CONVERSATION_CONTEXT_MESSAGE_LIMIT,
    build_recent_conversation_context,
    serialize_conversation_context,
)
from sql_assistant.platform.database_metadata_service import (
    DatabaseRoutineMetadata,
    DatabaseRoutinesMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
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
from sql_assistant.platform.prompt_context import sanitize_prompt_rows, sanitize_prompt_value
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


@dataclass(frozen=True)
class QueryRowLimitDecision:
    """Resolved row limit for a query execution."""

    row_limit: int
    source: str
    requested_row_limit: int | None = None


@dataclass(frozen=True)
class SchemaPromptContext:
    """Prompt-ready schema payload plus trace-safe selection metadata."""

    context: str
    metadata: dict[str, object]
    selected_tables: list[DatabaseTableMetadata]


@dataclass(frozen=True)
class SchemaContextSelectorResult:
    """LLM table-selection result for schema prompt context."""

    table_names: list[str]
    routine_names: list[str]
    confidence: float | None
    reason: str
    status: str
    fallback_reason: str | None = None


LLMChatSender = LLMJudgeChatSender
DEFAULT_QUERY_ROW_LIMIT = 20
MAX_QUERY_ROW_LIMIT = 100
DEFAULT_QUERY_TIMEOUT_SECONDS = 10
ANSWER_SYNTHESIS_RESULT_ROW_LIMIT = 20
FULL_SCHEMA_MAX_TABLES = 12
FULL_SCHEMA_MAX_COLUMNS = 160
MAX_SQL_GENERATION_SCHEMA_TABLES = 8
EXPANDED_SQL_GENERATION_SCHEMA_TABLES = 16
MAX_SQL_GENERATION_ROUTINES = 4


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

    selector_result = run_schema_context_selector(
        question=question,
        database_connection=database_connection,
        schema=schema,
        routines=routines,
        llm_connection=llm_connection,
        settings=settings,
        send_llm_chat=send_llm_chat,
    )
    base_metadata["schema_context_selector"] = serialize_schema_context_selector_metadata(
        selector_result
    )
    schema_prompt_context = build_schema_prompt_context(
        schema,
        question=question,
        selected_table_names=selector_result.table_names
        if selector_result.status == "used"
        else None,
    )
    schema_context = schema_prompt_context.context
    base_metadata["schema_context"] = schema_prompt_context.metadata
    if schema_hash is None:
        base_metadata["schema_hash"] = hash_text(serialize_schema_hash_context(schema))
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
        selected_schema_table_names=selector_result.table_names
        if selector_result.status == "used"
        else None,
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
                "llm_error_detail": _safe_llm_error_detail(error),
            },
        )
    try:
        draft = parse_sql_generation_response(llm_result.content)
    except ValueError as error:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.SQL_GENERATION,
            status=UsageEventStatus.FAILED,
            started_at=sql_generation_started_at,
            usage=llm_result.usage,
            error_code="parse_failed",
        )
        return QueryPipelineSkeletonResult(
            assistant_content="I could not parse the SQL generation response.",
            metadata={
                **base_metadata,
                "query_pipeline_status": "parse_failed",
                "parse_error": str(error),
            },
        )

    if draft.sql is None:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.SQL_GENERATION,
            status=UsageEventStatus.FAILED,
            started_at=sql_generation_started_at,
            usage=llm_result.usage,
            error_code="no_sql",
        )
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
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.SQL_GENERATION,
            status=UsageEventStatus.FAILED,
            started_at=sql_generation_started_at,
            usage=llm_result.usage,
            error_code="validation_failed",
        )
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
    schema_retry_metadata = {
        "attempted": False,
        "reason": None,
        "previous_warnings": [],
    }
    schema_retry_warnings = _schema_reference_retry_warnings(query_safety.warnings)
    if schema_retry_warnings:
        schema_retry_metadata = {
            "attempted": True,
            "reason": "unknown_schema_reference",
            "previous_warnings": schema_retry_warnings,
        }
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.SQL_GENERATION,
            status=UsageEventStatus.FAILED,
            started_at=sql_generation_started_at,
            usage=llm_result.usage,
            error_code="schema_context_retry",
        )
        expanded_schema_prompt_context = build_schema_prompt_context(
            schema,
            question=question,
            expanded=True,
        )
        base_metadata["schema_context"] = expanded_schema_prompt_context.metadata
        schema_context = expanded_schema_prompt_context.context
        retry_prompt = render_sql_generation_prompt(
            question=question,
            database_connection=database_connection,
            schema=schema,
            routines=routines,
            memory_context=memory_context,
            conversation_context=conversation_context_text,
            expanded_schema_context=True,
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
                        LLMMessage(role="user", content=retry_prompt),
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
                    "llm_error_detail": _safe_llm_error_detail(error),
                    "schema_retry": schema_retry_metadata,
                },
            )
        try:
            draft = parse_sql_generation_response(llm_result.content)
        except ValueError as error:
            _record_llm_usage_event(
                platform_session=platform_session,
                user=user,
                chat_session=chat_session,
                llm_connection=llm_connection,
                database_connection=database_connection,
                operation_type=UsageOperationType.SQL_GENERATION,
                status=UsageEventStatus.FAILED,
                started_at=sql_generation_started_at,
                usage=llm_result.usage,
                error_code="parse_failed",
            )
            return QueryPipelineSkeletonResult(
                assistant_content="I could not parse the SQL generation response.",
                metadata={
                    **base_metadata,
                    "query_pipeline_status": "parse_failed",
                    "parse_error": str(error),
                    "schema_retry": schema_retry_metadata,
                },
            )
        if draft.sql is None:
            _record_llm_usage_event(
                platform_session=platform_session,
                user=user,
                chat_session=chat_session,
                llm_connection=llm_connection,
                database_connection=database_connection,
                operation_type=UsageOperationType.SQL_GENERATION,
                status=UsageEventStatus.FAILED,
                started_at=sql_generation_started_at,
                usage=llm_result.usage,
                error_code="no_sql",
            )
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
                    "schema_retry": schema_retry_metadata,
                },
            )
        validation = validate_readonly_sql(draft.sql, dialect=dialect)
        sql_hash = hash_sql(draft.sql)
        if not validation.is_valid:
            _record_llm_usage_event(
                platform_session=platform_session,
                user=user,
                chat_session=chat_session,
                llm_connection=llm_connection,
                database_connection=database_connection,
                operation_type=UsageOperationType.SQL_GENERATION,
                status=UsageEventStatus.FAILED,
                started_at=sql_generation_started_at,
                usage=llm_result.usage,
                error_code="validation_failed",
            )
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
                    "schema_retry": schema_retry_metadata,
                },
            )
        query_safety = evaluate_generated_sql_safety(
            sql=draft.sql,
            dialect=dialect,
            schema=schema,
            validation_passed=True,
        )
        remaining_schema_retry_warnings = _schema_reference_retry_warnings(
            query_safety.warnings
        )
        if remaining_schema_retry_warnings:
            _record_llm_usage_event(
                platform_session=platform_session,
                user=user,
                chat_session=chat_session,
                llm_connection=llm_connection,
                database_connection=database_connection,
                operation_type=UsageOperationType.SQL_GENERATION,
                status=UsageEventStatus.FAILED,
                started_at=sql_generation_started_at,
                usage=llm_result.usage,
                error_code="schema_context_failed",
            )
            quality_judge = evaluate_deterministic_quality(
                question=question,
                sql=draft.sql,
                validation_passed=True,
                query_safety=query_safety,
                execution_status="not_started",
                memory_retrieval=memory_retrieval,
            )
            return QueryPipelineSkeletonResult(
                assistant_content=draft.explanation,
                metadata={
                    **base_metadata,
                    "query_pipeline_status": "schema_context_failed",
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
                    "sql_execution_status": "not_started",
                    "schema_retry": {
                        **schema_retry_metadata,
                        "remaining_warnings": remaining_schema_retry_warnings,
                    },
                },
            )
    row_limit_decision = resolve_query_row_limit(question)
    try:
        execution = execute_readonly_query(
            database_connection,
            settings,
            draft.sql,
            dialect=dialect,
            row_limit=row_limit_decision.row_limit,
            timeout_seconds=DEFAULT_QUERY_TIMEOUT_SECONDS,
        )
    except ReadOnlyQueryExecutionError as error:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.SQL_GENERATION,
            status=UsageEventStatus.FAILED,
            started_at=sql_generation_started_at,
            usage=llm_result.usage,
            error_code="execution_failed",
        )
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
                "schema_retry": schema_retry_metadata,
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
        "row_limit_source": row_limit_decision.source,
        "requested_row_limit": row_limit_decision.requested_row_limit,
    }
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
    result_coverage = evaluate_result_coverage(
        question=question,
        sql=draft.sql,
        schema=schema,
        database_connection=database_connection,
        settings=settings,
        dialect=dialect,
        execution_metadata=execution_metadata,
    )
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
                "schema_retry": schema_retry_metadata,
                "visualization": visualization_plan.to_dict(),
                "result_coverage": result_coverage,
                "sql_execution_status": "succeeded",
                "sql_execution": execution_metadata,
                "answer_synthesis_status": "failed",
                "answer_synthesis_error": error.__class__.__name__,
                "answer_synthesis_error_detail": _safe_llm_error_detail(error),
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
            "schema_retry": schema_retry_metadata,
            "visualization": visualization_plan.to_dict(),
            "result_coverage": result_coverage,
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
    expanded_schema_context: bool = False,
    selected_schema_table_names: Sequence[str] | None = None,
) -> str:
    """Render the SQL generation prompt with compact metadata context."""

    return render_prompt(
        PromptName.SQL_GENERATION,
        {
            "question": question,
            "dialect": database_connection.provider_type.value,
            "schema_context": build_schema_prompt_context(
                schema,
                question=question,
                expanded=expanded_schema_context,
                selected_table_names=selected_schema_table_names,
            ).context,
            "routine_context": serialize_routine_context(routines, question=question),
            "memory_context": memory_context,
            "conversation_context": conversation_context,
        },
    )


def resolve_query_row_limit(question: str) -> QueryRowLimitDecision:
    """Resolve a bounded result row limit from explicit user wording."""

    requested_row_limit = _extract_requested_row_limit(question)
    if requested_row_limit is None:
        return QueryRowLimitDecision(
            row_limit=DEFAULT_QUERY_ROW_LIMIT,
            source="default",
        )

    bounded_limit = max(1, min(requested_row_limit, MAX_QUERY_ROW_LIMIT))
    return QueryRowLimitDecision(
        row_limit=bounded_limit,
        source="user_requested_capped"
        if bounded_limit != requested_row_limit
        else "user_requested",
        requested_row_limit=requested_row_limit,
    )


def evaluate_result_coverage(
    *,
    question: str,
    sql: str,
    schema: DatabaseSchemaMetadata,
    database_connection: DatabaseConnection,
    settings: Settings,
    dialect: str,
    execution_metadata: dict[str, object],
) -> dict[str, object]:
    """Return deterministic metadata for broad-scope result coverage checks."""

    row_count = _integer_execution_metadata(execution_metadata, "row_count")
    row_limit = _integer_execution_metadata(execution_metadata, "row_limit")
    if not _has_broad_scope_intent(question):
        return _result_coverage_metadata("not_run", row_count=row_count, row_limit=row_limit)
    if row_count is None or row_limit is None:
        return _result_coverage_metadata(
            "not_run",
            row_count=row_count,
            row_limit=row_limit,
            warnings=["Result coverage could not be evaluated without execution counts."],
        )
    if row_count >= row_limit:
        return _result_coverage_metadata(
            "passed",
            row_count=row_count,
            row_limit=row_limit,
            warnings=["Result reached the configured row limit and may be capped."],
        )

    candidate_tables = _coverage_candidate_tables(
        sql=sql,
        schema=schema,
        dialect=dialect,
        result_columns=_string_list_execution_metadata(execution_metadata, "columns"),
    )
    table_counts: dict[str, int] = {}
    warnings: list[str] = []
    for table_name in candidate_tables:
        total_rows = _count_table_rows(
            database_connection,
            settings,
            table_name=table_name,
            dialect=dialect,
        )
        if total_rows is None:
            continue
        table_counts[table_name] = total_rows
        if total_rows > row_count:
            warnings.append(
                f"Result may not cover every {table_name} row; "
                f"{table_name} has {total_rows} rows but the query returned {row_count} rows."
            )

    status = "warning" if warnings else "passed"
    return _result_coverage_metadata(
        status,
        row_count=row_count,
        row_limit=row_limit,
        candidate_tables=candidate_tables,
        table_counts=table_counts,
        warnings=warnings,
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
    strongest_match = prompt_matches[0]
    is_strong_schema_match = strongest_match.score >= memory_retrieval.strong_similarity
    strategy = {
        "action": "adapt_top_sql" if is_strong_schema_match else "example_guided_generation",
        "top_memory_id": str(strongest_match.candidate.id),
        "top_similarity_score": strongest_match.score,
        "strong_similarity_threshold": memory_retrieval.strong_similarity,
        "require_schema_compatibility": True,
    }
    return json.dumps(
        {
            "strategy": strategy,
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
            "instruction": (
                "If strategy.action is adapt_top_sql, start from the top "
                "approved_sql and make only the changes needed for the current "
                "question and metadata. If strategy.action is "
                "example_guided_generation, use the examples as patterns and "
                "generate SQL from the provided metadata."
            ),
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


def serialize_schema_context(
    schema: DatabaseSchemaMetadata,
    *,
    question: str | None = None,
) -> str:
    """Serialize discovered table metadata for prompt context."""

    return build_schema_prompt_context(schema, question=question).context


def serialize_schema_hash_context(schema: DatabaseSchemaMetadata) -> str:
    """Serialize full schema metadata for stable schema hash fallback."""

    return json.dumps(
        {
            "tables": [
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
                    "primary_key_columns": list(table.primary_key_columns),
                    "foreign_keys": [
                        {
                            "columns": list(foreign_key.constrained_columns),
                            "referred_table": foreign_key.referred_table,
                            "referred_columns": list(foreign_key.referred_columns),
                        }
                        for foreign_key in table.foreign_keys
                    ],
                }
                for table in schema.tables
            ],
        },
        sort_keys=True,
    )


def run_schema_context_selector(
    *,
    question: str,
    database_connection: DatabaseConnection,
    schema: DatabaseSchemaMetadata,
    routines: DatabaseRoutinesMetadata | None,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    send_llm_chat: LLMChatSender = send_chat_request,
) -> SchemaContextSelectorResult:
    """Select schema tables with an optional bounded LLM preflight."""

    if not settings.schema_context_selector_llm_enabled:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema context selector is disabled.",
            status="disabled",
        )
    if _schema_fits_full_prompt(schema):
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema fits full prompt context.",
            status="skipped",
            fallback_reason="small_schema",
        )
    prompt = render_prompt(
        PromptName.SCHEMA_CONTEXT_SELECTOR,
        {
            "question": question,
            "dialect": database_connection.provider_type.value,
            "schema_catalog": serialize_schema_catalog(schema, routines),
        },
    )
    try:
        result = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=[
                    LLMMessage(
                        role="system",
                        content=(
                            "Return only JSON selecting schema context names; "
                            "do not generate SQL."
                        ),
                    ),
                    LLMMessage(role="user", content=prompt),
                ],
                temperature=0,
                max_tokens=settings.schema_context_selector_max_tokens,
                response_format="json",
            ),
        )
    except LLMClientError as error:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema context selector provider request failed.",
            status="fallback",
            fallback_reason=_safe_llm_error_detail(error),
        )
    try:
        selector_result = parse_schema_context_selector_response(
            result.content,
            schema=schema,
            routines=routines,
        )
    except ValueError as error:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema context selector returned an invalid response.",
            status="fallback",
            fallback_reason=str(error),
        )
    if not selector_result.table_names:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=selector_result.routine_names,
            confidence=selector_result.confidence,
            reason=selector_result.reason,
            status="fallback",
            fallback_reason="no_tables_selected",
        )
    return selector_result


def parse_schema_context_selector_response(
    content: str,
    *,
    schema: DatabaseSchemaMetadata,
    routines: DatabaseRoutinesMetadata | None,
) -> SchemaContextSelectorResult:
    """Parse and validate the schema-context selector JSON response."""

    try:
        payload = json.loads(_strip_json_fence(content))
    except json.JSONDecodeError as error:
        raise ValueError("Selector response was not valid JSON.") from error
    if not isinstance(payload, dict):
        raise ValueError("Selector response JSON must be an object.")

    table_names = _selector_name_list(payload.get("table_names"), "table_names")
    routine_names = _selector_name_list(payload.get("routine_names"), "routine_names")
    known_table_names = {table.name for table in schema.tables}
    unknown_table_names = sorted(set(table_names) - known_table_names)
    if unknown_table_names:
        raise ValueError(
            f"Selector returned unknown table names: {', '.join(unknown_table_names)}"
        )
    known_routine_names = {
        routine.name for routine in routines.routines
    } if routines is not None else set()
    unknown_routine_names = sorted(set(routine_names) - known_routine_names)
    if unknown_routine_names:
        raise ValueError(
            f"Selector returned unknown routine names: {', '.join(unknown_routine_names)}"
        )
    reason = payload.get("reason")
    return SchemaContextSelectorResult(
        table_names=table_names,
        routine_names=routine_names,
        confidence=_optional_float(payload.get("confidence")),
        reason=reason if isinstance(reason, str) and reason.strip() else "",
        status="used",
    )


def serialize_schema_context_selector_metadata(
    result: SchemaContextSelectorResult,
) -> dict[str, object]:
    """Serialize selector result for assistant message metadata."""

    return {
        "status": result.status,
        "selected_tables": result.table_names,
        "selected_routines": result.routine_names,
        "confidence": result.confidence,
        "reason": result.reason,
        "fallback_reason": result.fallback_reason,
    }


def serialize_schema_catalog(
    schema: DatabaseSchemaMetadata,
    routines: DatabaseRoutinesMetadata | None,
) -> str:
    """Serialize compact schema catalog for table selection preflight."""

    return json.dumps(
        {
            "tables": [
                {
                    "name": _sanitize_prompt_text(table.name),
                    "column_count": len(table.columns),
                    "columns": [
                        _sanitize_prompt_text(column.name)
                        for column in table.columns[:12]
                    ],
                    "primary_key_columns": _sanitize_prompt_text_list(
                        table.primary_key_columns
                    ),
                    "foreign_key_tables": sorted(
                        {
                            _sanitize_prompt_text(foreign_key.referred_table)
                            for foreign_key in table.foreign_keys
                            if foreign_key.referred_table
                        }
                    ),
                }
                for table in schema.tables
            ],
            "routines": [
                {
                    "name": _sanitize_prompt_text(routine.name),
                    "type": _sanitize_prompt_text(routine.routine_type),
                }
                for routine in (routines.routines if routines is not None else [])
            ][:MAX_SQL_GENERATION_ROUTINES],
        },
        sort_keys=True,
    )


def build_schema_prompt_context(
    schema: DatabaseSchemaMetadata,
    *,
    question: str | None = None,
    expanded: bool = False,
    selected_table_names: Sequence[str] | None = None,
) -> SchemaPromptContext:
    """Build prompt schema context with trace-safe selection metadata."""

    if selected_table_names is not None and not expanded:
        selected_tables, mode, confidence = _select_schema_tables_by_names(
            schema,
            selected_table_names,
        )
    else:
        selected_tables, mode, confidence = _select_schema_tables_for_prompt(
            schema,
            question,
            expanded=expanded,
        )
    tables = [
        {
            "name": _sanitize_prompt_text(table.name),
            "columns": [
                {
                    "name": _sanitize_prompt_text(column.name),
                    "type": _sanitize_prompt_text(column.data_type),
                    "nullable": column.is_nullable,
                }
                for column in table.columns
            ],
            "primary_key_columns": _sanitize_prompt_text_list(table.primary_key_columns),
            "foreign_keys": [
                {
                    "columns": _sanitize_prompt_text_list(foreign_key.constrained_columns),
                    "referred_table": _sanitize_prompt_text_or_none(
                        foreign_key.referred_table
                    ),
                    "referred_columns": _sanitize_prompt_text_list(
                        foreign_key.referred_columns
                    ),
                }
                for foreign_key in table.foreign_keys
            ],
        }
        for table in selected_tables
    ]
    selected_table_names = [table.name for table in selected_tables]
    omitted_table_count = max(len(schema.tables) - len(selected_tables), 0)
    selection = {
        "mode": mode,
        "table_count": len(selected_tables),
        "total_table_count": len(schema.tables),
        "selected_tables": selected_table_names,
        "omitted_table_count": omitted_table_count,
        "selection_confidence": confidence,
    }
    payload = {
        "selection": selection,
        "available_tables": [
            {
                "name": _sanitize_prompt_text(table.name),
                "column_count": len(table.columns),
                "primary_key_columns": _sanitize_prompt_text_list(
                    table.primary_key_columns
                ),
            }
            for table in schema.tables
        ],
        "tables": tables,
    }
    return SchemaPromptContext(
        context=json.dumps(payload, sort_keys=True),
        metadata=selection,
        selected_tables=selected_tables,
    )


def serialize_routine_context(
    routines: DatabaseRoutinesMetadata | None,
    *,
    question: str | None = None,
) -> str:
    """Serialize discovered routine metadata for prompt context."""

    if routines is None:
        return "none"
    selected_routines = _select_routines_for_prompt(routines, question)
    if not selected_routines:
        return "none"
    routine_payload = [
        {
            "schema": _sanitize_prompt_text_or_none(routine.schema_name),
            "name": _sanitize_prompt_text(routine.name),
            "type": _sanitize_prompt_text(routine.routine_type),
            "return_type": _sanitize_prompt_text_or_none(routine.return_type),
            "parameters": [
                {
                    "name": _sanitize_prompt_text_or_none(parameter.name),
                    "type": _sanitize_prompt_text_or_none(parameter.data_type),
                    "mode": _sanitize_prompt_text_or_none(parameter.mode),
                }
                for parameter in routine.parameters
            ],
        }
        for routine in selected_routines
    ]
    return json.dumps(
        {
            "selection": {
                "mode": "filtered"
                if len(selected_routines) < len(routines.routines)
                else "full",
                "routine_count": len(selected_routines),
                "total_routine_count": len(routines.routines),
            },
            "routines": routine_payload,
        },
        sort_keys=True,
    )


def _sanitize_prompt_text(value: str) -> str:
    """Return a bounded string for prompt metadata payloads."""

    return cast(str, sanitize_prompt_value(value))


def _sanitize_prompt_text_or_none(value: str | None) -> str | None:
    """Return a bounded optional string for prompt metadata payloads."""

    if value is None:
        return None
    return _sanitize_prompt_text(value)


def _sanitize_prompt_text_list(values: Sequence[str]) -> list[str]:
    """Return bounded strings for prompt metadata list payloads."""

    return [_sanitize_prompt_text(value) for value in values]


def _select_schema_tables_for_prompt(
    schema: DatabaseSchemaMetadata,
    question: str | None,
    *,
    expanded: bool = False,
) -> tuple[list[DatabaseTableMetadata], str, float]:
    if _schema_fits_full_prompt(schema):
        return schema.tables, "full", 1.0

    table_limit = (
        EXPANDED_SQL_GENERATION_SCHEMA_TABLES
        if expanded
        else MAX_SQL_GENERATION_SCHEMA_TABLES
    )
    return _select_schema_tables_for_prompt_with_limit(
        schema,
        question,
        table_limit=table_limit,
        mode="expanded_retry" if expanded else "deterministic_filtered",
    )


def _select_schema_tables_by_names(
    schema: DatabaseSchemaMetadata,
    selected_table_names: Sequence[str],
) -> tuple[list[DatabaseTableMetadata], str, float]:
    requested_table_names = set(selected_table_names)
    selected_table_names_with_neighbors = set(requested_table_names)
    for table in schema.tables:
        if table.name in requested_table_names:
            for foreign_key in table.foreign_keys:
                if foreign_key.referred_table:
                    selected_table_names_with_neighbors.add(foreign_key.referred_table)
        if any(
            foreign_key.referred_table in requested_table_names
            for foreign_key in table.foreign_keys
        ):
            selected_table_names_with_neighbors.add(table.name)
    selected_tables = [
        table for table in schema.tables if table.name in selected_table_names_with_neighbors
    ][:MAX_SQL_GENERATION_SCHEMA_TABLES]
    if not selected_tables:
        return _select_schema_tables_for_prompt_with_limit(
            schema,
            None,
            table_limit=MAX_SQL_GENERATION_SCHEMA_TABLES,
            mode="deterministic_filtered",
        )
    return selected_tables, "llm_selected", 1.0


def _select_schema_tables_for_prompt_with_limit(
    schema: DatabaseSchemaMetadata,
    question: str | None,
    *,
    table_limit: int,
    mode: str,
) -> tuple[list[DatabaseTableMetadata], str, float]:
    if not question:
        return schema.tables[:table_limit], mode, 0.0

    question_terms = _prompt_selection_terms(question)
    if not question_terms:
        return schema.tables[:table_limit], mode, 0.0

    table_scores = {
        table.name: _table_prompt_score(table, question_terms)
        for table in schema.tables
    }
    matched_table_names = {
        table_name for table_name, score in table_scores.items() if score > 0
    }
    if not matched_table_names:
        return schema.tables[:table_limit], mode, 0.0

    selected_table_names = set(matched_table_names)
    for table in schema.tables:
        if table.name in matched_table_names:
            for foreign_key in table.foreign_keys:
                if foreign_key.referred_table:
                    selected_table_names.add(foreign_key.referred_table)
        if any(
            foreign_key.referred_table in matched_table_names
            for foreign_key in table.foreign_keys
        ):
            selected_table_names.add(table.name)

    ranked_tables = sorted(
        schema.tables,
        key=lambda table: (
            table.name not in selected_table_names,
            -table_scores.get(table.name, 0),
            table.name,
        ),
    )
    selected_tables = [
        table for table in ranked_tables if table.name in selected_table_names
    ][:table_limit]
    if not selected_tables:
        return schema.tables[:table_limit], mode, 0.0
    confidence = min(
        1.0,
        max(table_scores.get(table.name, 0) for table in selected_tables) / 3,
    )
    return selected_tables, mode, round(confidence, 4)


def _schema_fits_full_prompt(schema: DatabaseSchemaMetadata) -> bool:
    return (
        len(schema.tables) <= FULL_SCHEMA_MAX_TABLES
        and _schema_column_count(schema) <= FULL_SCHEMA_MAX_COLUMNS
    )


def _schema_column_count(schema: DatabaseSchemaMetadata) -> int:
    return sum(len(table.columns) for table in schema.tables)


def _select_routines_for_prompt(
    routines: DatabaseRoutinesMetadata,
    question: str | None,
) -> list[DatabaseRoutineMetadata]:
    if not question:
        return routines.routines[:MAX_SQL_GENERATION_ROUTINES]

    question_terms = _prompt_selection_terms(question)
    if not question_terms:
        return routines.routines[:MAX_SQL_GENERATION_ROUTINES]

    scored_routines = [
        (routine, _routine_prompt_score(routine, question_terms))
        for routine in routines.routines
    ]
    matched_routines = [
        (routine, score) for routine, score in scored_routines if score > 0
    ]
    if not matched_routines:
        return []

    return [
        routine
        for routine, _score in sorted(
            matched_routines,
            key=lambda item: (-item[1], item[0].name),
        )[:MAX_SQL_GENERATION_ROUTINES]
    ]


def _table_prompt_score(
    table: DatabaseTableMetadata,
    question_terms: set[str],
) -> int:
    score = _identifier_prompt_score(table.name, question_terms) * 3
    for column in table.columns:
        score += _identifier_prompt_score(column.name, question_terms)
    return score


def _routine_prompt_score(
    routine: DatabaseRoutineMetadata,
    question_terms: set[str],
) -> int:
    score = _identifier_prompt_score(routine.name, question_terms) * 3
    if routine.return_type:
        score += _identifier_prompt_score(routine.return_type, question_terms)
    for parameter in routine.parameters:
        if parameter.name:
            score += _identifier_prompt_score(parameter.name, question_terms)
        if parameter.data_type:
            score += _identifier_prompt_score(parameter.data_type, question_terms)
    return score


def _identifier_prompt_score(identifier: str, question_terms: set[str]) -> int:
    identifier_terms = _prompt_selection_terms(identifier)
    score = 0
    for question_term in question_terms:
        if len(question_term) < 3:
            continue
        if any(
            question_term in identifier_term or identifier_term in question_term
            for identifier_term in identifier_terms
            if len(identifier_term) >= 3
        ):
            score += 1
    return score


def _prompt_selection_terms(value: str) -> set[str]:
    normalized_value = value.casefold().replace("_", " ")
    return {
        term
        for term in re.split(r"[^a-z0-9]+", normalized_value)
        if len(term) >= 3
    }


def _selector_name_list(value: object, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"Selector field '{field_name}' must be an array.")
    names: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"Selector field '{field_name}' must contain strings.")
        names.append(item.strip())
    return names


def serialize_result_context(execution_metadata: dict[str, object]) -> str:
    """Serialize bounded result rows for answer synthesis."""

    rows = execution_metadata.get("rows", [])
    bounded_rows = rows[:ANSWER_SYNTHESIS_RESULT_ROW_LIMIT] if isinstance(rows, list) else []
    safe_rows = [row for row in bounded_rows if isinstance(row, dict)]
    return json.dumps(
        {
            "columns": execution_metadata.get("columns", []),
            "sample_rows": sanitize_prompt_rows(cast(list[dict[str, object]], safe_rows)),
            "row_count": execution_metadata.get("row_count", 0),
            "sample_row_count": len(safe_rows),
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


def _safe_llm_error_detail(error: LLMClientError) -> str:
    """Return a provider error summary that does not include request payloads or secrets."""

    detail = str(error).strip()
    return detail or error.__class__.__name__


def _extract_requested_row_limit(question: str) -> int | None:
    normalized_question = question.casefold()
    patterns = (
        r"\b(?:top|first|limit)\s+(\d{1,4})\b",
        r"\b(?:show|list|return|get|display)\s+(?:me\s+)?(?:the\s+)?"
        r"(?:first\s+|top\s+)?(\d{1,4})\b",
        r"\b(?:ilk|top|limit)\s+(\d{1,4})\b",
        r"\b(\d{1,4})\s+(?:satır|kayıt|sonuç|adet|tane|kişi|personel|"
        r"personeli|müşteri|müşteriyi|customer|customers|staff|rows|records|results)"
        r"\s+(?:göster|listele|getir|döndür|show|list|return)\b",
        r"\b(?:göster|listele|getir|döndür)\s+(?:ilk\s+|top\s+)?(\d{1,4})\b",
    )
    for pattern in patterns:
        match = re.search(pattern, normalized_question)
        if match:
            return int(match.group(1))
    return None


def _has_broad_scope_intent(question: str) -> bool:
    normalized_question = question.casefold()
    ranking_terms = (
        "top",
        "highest",
        "lowest",
        "most",
        "least",
        "best",
        "en çok",
        "en fazla",
        "en yüksek",
        "en düşük",
        "en az",
    )
    if any(term in normalized_question for term in ranking_terms):
        return False
    broad_terms = ("all", "each", "every", "her", "tüm", "bütün", "tamamı")
    return any(term in normalized_question for term in broad_terms)


def _coverage_candidate_tables(
    *,
    sql: str,
    schema: DatabaseSchemaMetadata,
    dialect: str,
    result_columns: list[str],
) -> list[str]:
    referenced_tables = _referenced_table_names(sql, dialect)
    if not referenced_tables or not result_columns:
        return []

    result_column_names = {_normalize_identifier(column) for column in result_columns}
    schema_tables = {table.name: table for table in schema.tables}
    candidates: set[str] = set()
    for table_name in referenced_tables:
        table = schema_tables.get(table_name)
        if table is None:
            continue
        if any(
            _normalize_identifier(column) in result_column_names
            for column in table.primary_key_columns
        ):
            candidates.add(table.name)
        for foreign_key in table.foreign_keys:
            if all(
                _normalize_identifier(column) in result_column_names
                for column in foreign_key.constrained_columns
            ):
                referred_table = foreign_key.referred_table
                if referred_table is not None and referred_table in schema_tables:
                    candidates.add(referred_table)

    return sorted(candidates)


def _referenced_table_names(sql: str, dialect: str) -> set[str]:
    try:
        expression = sqlglot.parse_one(sql, read=dialect)
    except ParseError:
        return set()
    return {
        str(table.name)
        for table in expression.find_all(exp.Table)
        if table.name
    }


def _count_table_rows(
    database_connection: DatabaseConnection,
    settings: Settings,
    *,
    table_name: str,
    dialect: str,
) -> int | None:
    sql = f"SELECT COUNT(*) AS row_count FROM {_quote_identifier(table_name, dialect)}"
    try:
        result = execute_readonly_query(
            database_connection,
            settings,
            sql,
            dialect=dialect,
            row_limit=1,
            timeout_seconds=DEFAULT_QUERY_TIMEOUT_SECONDS,
        )
    except ReadOnlyQueryExecutionError:
        return None
    if not result.rows:
        return None
    value = result.rows[0].get("row_count")
    return value if isinstance(value, int) else None


def _quote_identifier(identifier: str, dialect: str) -> str:
    escaped_identifier = identifier.replace('"', '""')
    if dialect == "mysql":
        return f"`{identifier.replace('`', '``')}`"
    if dialect == "tsql":
        return f"[{identifier.replace(']', ']]')}]"
    return f'"{escaped_identifier}"'


def _normalize_identifier(identifier: str) -> str:
    return identifier.casefold().strip('"`[]')


def _result_coverage_metadata(
    status: str,
    *,
    row_count: int | None,
    row_limit: int | None,
    candidate_tables: list[str] | None = None,
    table_counts: dict[str, int] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, object]:
    return {
        "status": status,
        "mode": "deterministic",
        "row_count": row_count,
        "row_limit": row_limit,
        "candidate_tables": candidate_tables or [],
        "table_counts": table_counts or {},
        "warnings": warnings or [],
    }


def _integer_execution_metadata(metadata: dict[str, object], key: str) -> int | None:
    value = metadata.get(key)
    return value if isinstance(value, int) else None


def _string_list_execution_metadata(metadata: dict[str, object], key: str) -> list[str]:
    value = metadata.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


def _schema_reference_retry_warnings(warnings: list[str]) -> list[str]:
    return [
        warning
        for warning in warnings
        if warning.startswith("Unknown table referenced:")
        or warning.startswith("Unknown column referenced:")
        or warning.startswith("Unknown table or alias referenced for column:")
        or warning.startswith("Unknown unqualified column referenced:")
    ]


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
    if status in {"used", "no_match"}:
        return UsageEventStatus.SUCCEEDED
    if status in {"no_embedding", "not_configured"}:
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
