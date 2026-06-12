from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from textwrap import dedent
from time import perf_counter
from typing import cast

import sqlglot
from sqlalchemy.orm import Session
from sqlglot import expressions as exp
from sqlglot.errors import ParseError

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMChatResult,
    LLMMessage,
    LLMUsageMetadata,
)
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
    LLMProviderType,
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
    ReadOnlyQueryExecutionResult,
    execute_readonly_query,
)
from sql_assistant.platform.query_memory_retrieval_service import (
    QueryMemoryRetrievalResult,
    retrieve_approved_query_memories,
)
from sql_assistant.platform.query_safety_service import (
    QuerySafetyCheckResult,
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
SQL_REPAIR_SYSTEM_PROMPT = (
    "Repair one failed read-only SQL query. Return only a JSON object with sql, "
    "confidence, and explanation fields."
)
ANSWER_SYNTHESIS_SYSTEM_PROMPT = (
    "Answer concisely using only the provided SQL result and execution metadata. "
    "Output only the final answer in the user's language. Do not include any "
    "reasoning, planning, step-by-step thinking, English meta-commentary, or "
    "references to row_count/row_limit/metadata field names. Start directly with "
    "the answer."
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
class SQLExecutionRepairResult:
    """A one-shot repair result for SQL that passed validation but failed execution."""

    draft: SQLGenerationDraft
    query_safety: QuerySafetyCheckResult
    execution: ReadOnlyQueryExecutionResult
    llm_result: LLMChatResult
    request_metadata: dict[str, object | None]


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
MIN_LLM_STAGE_TIMEOUT_SECONDS = 0.25


def _llm_request_messages(
    *,
    system_prompt: str,
    user_prompt: str,
    llm_connection: LLMProviderConnection,
) -> list[LLMMessage]:
    """Build provider-compatible messages for fragile OpenAI-compatible gateways."""

    if llm_connection.provider_type == LLMProviderType.OPENAI_COMPATIBLE:
        return [
            LLMMessage(
                role="user",
                content=f"{system_prompt}\n\n{user_prompt}",
            )
        ]
    return [
        LLMMessage(role="system", content=system_prompt),
        LLMMessage(role="user", content=user_prompt),
    ]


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

    pipeline_started_at = perf_counter()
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

    dialect = get_sqlglot_dialect(database_connection.provider_type)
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
    required_table_sources = _required_schema_table_sources(
        conversation_messages=conversation_messages or [],
        memory_retrieval=memory_retrieval,
        dialect=dialect,
    )
    base_metadata["memory_strategy"] = serialize_memory_strategy_metadata(
        memory_retrieval,
        dialect=dialect,
        required_table_sources=required_table_sources,
    )
    schema_prompt_context = build_schema_prompt_context(
        schema,
        question=question,
        selected_table_names=selector_result.table_names
        if selector_result.status == "used"
        else None,
        required_table_sources=required_table_sources,
    )
    schema_context = schema_prompt_context.context
    base_metadata["schema_context"] = schema_prompt_context.metadata
    if schema_hash is None:
        base_metadata["schema_hash"] = hash_text(serialize_schema_hash_context(schema))
        schema_hash = str(base_metadata["schema_hash"])
    if routine_hash is None and routines is not None:
        base_metadata["routine_hash"] = hash_text(serialize_routine_context(routines))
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
        routines=routines if settings.sql_generation_include_routine_context else None,
        memory_context=memory_context,
        conversation_context=conversation_context_text,
        selected_schema_table_names=selector_result.table_names
        if selector_result.status == "used"
        else None,
        required_schema_table_sources=required_table_sources,
    )

    sql_generation_response_format = _json_response_format_for_connection(
        llm_connection,
        settings,
    )
    sql_generation_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        settings,
        stage_cap_seconds=settings.sql_generation_timeout_seconds,
        reserve_seconds=1.0,
    )
    if sql_generation_timeout is None:
        return QueryPipelineSkeletonResult(
            assistant_content="I could not generate SQL before the pipeline time budget expired.",
            metadata={
                **base_metadata,
                "query_pipeline_status": "pipeline_timeout",
                "pipeline_timeout_stage": "sql_generation",
            },
        )
    sql_generation_request_metadata = _llm_request_usage_metadata(
        llm_connection,
        response_format=sql_generation_response_format,
        max_tokens=settings.sql_generation_max_tokens,
        timeout_seconds=sql_generation_timeout,
    )
    sql_generation_started_at = perf_counter()
    try:
        llm_result = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=_llm_request_messages(
                    system_prompt=SQL_GENERATION_SYSTEM_PROMPT,
                    user_prompt=prompt,
                    llm_connection=llm_connection,
                ),
                temperature=0,
                response_format=sql_generation_response_format,
                max_tokens=settings.sql_generation_max_tokens,
                timeout_seconds=sql_generation_timeout,
                seed=settings.llm_request_seed,
                top_p=settings.llm_request_top_p,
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
            request_metadata=sql_generation_request_metadata,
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
            request_metadata=sql_generation_request_metadata,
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
            request_metadata=sql_generation_request_metadata,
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

    base_metadata["memory_strategy"] = serialize_memory_strategy_metadata(
        memory_retrieval,
        dialect=dialect,
        required_table_sources=required_table_sources,
        generated_sql=draft.sql,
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
            request_metadata=sql_generation_request_metadata,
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
    schema_retry_metadata: dict[str, object] = {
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
            request_metadata=sql_generation_request_metadata,
        )
        retry_required_table_sources = {
            **required_table_sources,
            **{
                table_name: ("retry",)
                for table_name in _warning_referenced_table_names(
                    schema_retry_warnings
                )
            },
        }
        expanded_schema_prompt_context = build_schema_prompt_context(
            schema,
            question=question,
            expanded=True,
            required_table_sources=retry_required_table_sources,
        )
        base_metadata["schema_context"] = expanded_schema_prompt_context.metadata
        schema_context = expanded_schema_prompt_context.context
        retry_prompt = render_sql_generation_prompt(
            question=question,
            database_connection=database_connection,
            schema=schema,
            routines=routines if settings.sql_generation_include_routine_context else None,
            memory_context=memory_context,
            conversation_context=conversation_context_text,
            expanded_schema_context=True,
            required_schema_table_sources=retry_required_table_sources,
        )
        sql_generation_timeout = _remaining_pipeline_timeout_seconds(
            pipeline_started_at,
            settings,
            stage_cap_seconds=settings.sql_generation_timeout_seconds,
            reserve_seconds=1.0,
        )
        if sql_generation_timeout is None:
            return QueryPipelineSkeletonResult(
                assistant_content=(
                    "I could not retry SQL generation before the pipeline time budget "
                    "expired."
                ),
                metadata={
                    **base_metadata,
                    "query_pipeline_status": "pipeline_timeout",
                    "pipeline_timeout_stage": "schema_retry",
                    "schema_retry": schema_retry_metadata,
                },
            )
        sql_generation_request_metadata = _llm_request_usage_metadata(
            llm_connection,
            response_format=sql_generation_response_format,
            max_tokens=settings.sql_generation_max_tokens,
            timeout_seconds=sql_generation_timeout,
        )
        sql_generation_started_at = perf_counter()
        try:
            llm_result = send_llm_chat(
                llm_connection,
                settings,
                LLMChatRequest(
                    model="",
                    messages=_llm_request_messages(
                        system_prompt=SQL_GENERATION_SYSTEM_PROMPT,
                        user_prompt=retry_prompt,
                        llm_connection=llm_connection,
                    ),
                    temperature=0,
                    response_format=sql_generation_response_format,
                    max_tokens=settings.sql_generation_max_tokens,
                    timeout_seconds=sql_generation_timeout,
                    seed=settings.llm_request_seed,
                    top_p=settings.llm_request_top_p,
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
                request_metadata=sql_generation_request_metadata,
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
                request_metadata=sql_generation_request_metadata,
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
                request_metadata=sql_generation_request_metadata,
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
        base_metadata["memory_strategy"] = serialize_memory_strategy_metadata(
            memory_retrieval,
            dialect=dialect,
            required_table_sources=required_table_sources,
            generated_sql=draft.sql,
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
                request_metadata=sql_generation_request_metadata,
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
                request_metadata=sql_generation_request_metadata,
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
    validated_sql = cast(str, draft.sql)
    try:
        execution = execute_readonly_query(
            database_connection,
            settings,
            validated_sql,
            dialect=dialect,
            row_limit=row_limit_decision.row_limit,
            timeout_seconds=settings.query_execution_timeout_seconds,
        )
    except ReadOnlyQueryExecutionError as error:
        repair_result = _attempt_execution_repair(
            question=question,
            failed_sql=validated_sql,
            execution_error=error,
            schema_context=schema_context,
            schema=schema,
            routine_context=serialize_routine_context(routines, question=question)
            if settings.sql_generation_include_routine_context
            else "none",
            memory_context=memory_context,
            conversation_context=conversation_context_text,
            dialect=dialect,
            database_connection=database_connection,
            settings=settings,
            llm_connection=llm_connection,
            row_limit=row_limit_decision.row_limit,
            send_llm_chat=send_llm_chat,
        )
        if repair_result is not None:
            draft = repair_result.draft
            query_safety = repair_result.query_safety
            execution = repair_result.execution
            llm_result = repair_result.llm_result
            sql_hash = hash_sql(cast(str, draft.sql))
            sql_generation_request_metadata = repair_result.request_metadata
            schema_retry_metadata = {
                **schema_retry_metadata,
                "execution_repair": {
                    "attempted": True,
                    "status": "succeeded",
                },
            }
        else:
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
                request_metadata=sql_generation_request_metadata,
            )
            quality_judge = evaluate_deterministic_quality(
                question=question,
                    sql=validated_sql,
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
                        "sql": validated_sql,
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
                    "schema_retry": {
                        **schema_retry_metadata,
                        "execution_repair": {
                            "attempted": True,
                            "status": "failed",
                        },
                    },
                    "sql_execution_status": "failed",
                    "sql_execution_error": error.__class__.__name__,
                },
            )

    generated_sql = cast(str, draft.sql)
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
        request_metadata=sql_generation_request_metadata,
    )
    result_coverage = evaluate_result_coverage(
        question=question,
        sql=generated_sql,
        schema=schema,
        database_connection=database_connection,
        settings=settings,
        dialect=dialect,
        execution_metadata=execution_metadata,
    )
    answer_prompt = render_answer_synthesis_prompt(
        question=question,
        sql=generated_sql,
        execution_metadata=execution_metadata,
    )
    answer_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        settings,
        stage_cap_seconds=settings.answer_synthesis_timeout_seconds,
        reserve_seconds=0.05,
    )
    if answer_timeout is None or not settings.answer_synthesis_llm_enabled:
        # Default fast path: skip the second LLM round-trip and answer from the
        # SQL-generation explanation. Enable answer_synthesis_llm_enabled for a
        # dedicated natural-language answer (optionally at low reasoning effort).
        answer_status = (
            "skipped_timeout_budget"
            if answer_timeout is None
            else "deterministic"
        )
        answer_content = draft.explanation
        quality_judge = evaluate_deterministic_quality(
            question=question,
            sql=generated_sql,
            validation_passed=True,
            query_safety=query_safety,
            execution_status="succeeded",
            execution_metadata=execution_metadata,
            answer_synthesis_status="skipped",
            memory_retrieval=memory_retrieval,
        )
        serialized_query_safety = serialize_query_safety_metadata(query_safety)
        serialized_quality_judge = serialize_quality_judge_metadata(quality_judge)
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
        return QueryPipelineSkeletonResult(
            assistant_content=answer_content,
            metadata={
                **base_metadata,
                "query_pipeline_status": "answered",
                "sql_generation": {
                    "sql": generated_sql,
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
                "llm_judge": {"status": "skipped"},
                "schema_retry": schema_retry_metadata,
                "visualization": visualization_plan.to_dict(),
                "result_coverage": result_coverage,
                "sql_execution_status": "succeeded",
                "sql_execution": execution_metadata,
                "answer_synthesis_status": answer_status,
            },
        )

    answer_request_metadata = _llm_request_usage_metadata(
        llm_connection,
        response_format=None,
        max_tokens=500,
        timeout_seconds=answer_timeout,
    )
    answer_synthesis_started_at = perf_counter()
    try:
        answer_result = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=_llm_request_messages(
                    system_prompt=ANSWER_SYNTHESIS_SYSTEM_PROMPT,
                    user_prompt=answer_prompt,
                    llm_connection=llm_connection,
                ),
                temperature=0,
                max_tokens=500,
                timeout_seconds=answer_timeout,
                seed=settings.llm_request_seed,
                top_p=settings.llm_request_top_p,
                reasoning_effort=settings.answer_synthesis_reasoning_effort,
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
            request_metadata=answer_request_metadata,
        )
        visualization_plan = skipped_visualization_plan(
            "Answer synthesis failed; visualization planner was skipped."
        )
        quality_judge = evaluate_deterministic_quality(
            question=question,
            sql=generated_sql,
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
                    "sql": generated_sql,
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
        request_metadata=answer_request_metadata,
    )

    answer_content = answer_result.content.strip()
    if not answer_content or _looks_like_reasoning_leak(answer_content):
        answer_content = draft.explanation
    quality_judge = evaluate_deterministic_quality(
        question=question,
        sql=generated_sql,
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
            generated_sql=generated_sql,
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
            request_metadata=_llm_request_usage_metadata(
                llm_connection,
                response_format="json",
                max_tokens=settings.llm_judge_max_tokens,
                timeout_seconds=None,
            ),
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
    if (
        settings.visualization_planner_enabled
        and settings.visualization_planner_llm_enabled
        and (
            visualization_plan.usage is not None
            or visualization_plan.response_format is not None
            or visualization_plan.provider_error_code is not None
        )
    ):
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
            request_metadata=_llm_request_usage_metadata(
                llm_connection,
                response_format=visualization_plan.response_format or "json",
                max_tokens=settings.visualization_planner_max_tokens,
                timeout_seconds=settings.visualization_planner_timeout_seconds,
            ),
        )

    return QueryPipelineSkeletonResult(
        assistant_content=answer_content,
        metadata={
            **base_metadata,
            "query_pipeline_status": "answered",
            "sql_generation": {
                "sql": generated_sql,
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
    required_schema_table_sources: Mapping[str, Sequence[str]] | None = None,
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
                required_table_sources=required_schema_table_sources,
            ).context,
            "routine_context": serialize_routine_context(routines, question=question),
            "memory_context": memory_context,
            "conversation_context": conversation_context,
        },
    )


def _attempt_execution_repair(
    *,
    question: str,
    failed_sql: str,
    execution_error: ReadOnlyQueryExecutionError,
    schema_context: str,
    schema: DatabaseSchemaMetadata,
    routine_context: str,
    memory_context: str,
    conversation_context: str,
    dialect: str,
    database_connection: DatabaseConnection,
    settings: Settings,
    llm_connection: LLMProviderConnection,
    row_limit: int,
    send_llm_chat: LLMChatSender,
) -> SQLExecutionRepairResult | None:
    """Try one bounded repair when SQL validates but fails in the database."""

    response_format = _json_response_format_for_connection(llm_connection, settings)
    timeout_seconds = min(settings.sql_generation_timeout_seconds, 1.0)
    request_metadata = _llm_request_usage_metadata(
        llm_connection,
        response_format=response_format,
        max_tokens=settings.sql_generation_max_tokens,
        timeout_seconds=timeout_seconds,
    )
    repair_prompt = _render_sql_execution_repair_prompt(
        question=question,
        failed_sql=failed_sql,
        execution_error=execution_error,
        schema_context=schema_context,
        routine_context=routine_context,
        memory_context=memory_context,
        conversation_context=conversation_context,
        dialect=dialect,
    )
    try:
        llm_result = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=_llm_request_messages(
                    system_prompt=SQL_REPAIR_SYSTEM_PROMPT,
                    user_prompt=repair_prompt,
                    llm_connection=llm_connection,
                ),
                temperature=0,
                response_format=response_format,
                max_tokens=settings.sql_generation_max_tokens,
                timeout_seconds=timeout_seconds,
                seed=settings.llm_request_seed,
                top_p=settings.llm_request_top_p,
            ),
        )
        draft = parse_sql_generation_response(llm_result.content)
    except (LLMClientError, ValueError):
        return None
    if draft.sql is None:
        return None
    validation = validate_readonly_sql(draft.sql, dialect=dialect)
    if not validation.is_valid:
        return None
    query_safety = evaluate_generated_sql_safety(
        sql=draft.sql,
        dialect=dialect,
        schema=schema,
        validation_passed=True,
    )
    if _schema_reference_retry_warnings(query_safety.warnings):
        return None
    try:
        execution = execute_readonly_query(
            database_connection,
            settings,
            draft.sql,
            dialect=dialect,
            row_limit=row_limit,
            timeout_seconds=settings.query_execution_timeout_seconds,
        )
    except ReadOnlyQueryExecutionError:
        return None
    return SQLExecutionRepairResult(
        draft=draft,
        query_safety=query_safety,
        execution=execution,
        llm_result=llm_result,
        request_metadata=request_metadata,
    )


def _render_sql_execution_repair_prompt(
    *,
    question: str,
    failed_sql: str,
    execution_error: ReadOnlyQueryExecutionError,
    schema_context: str,
    routine_context: str,
    memory_context: str,
    conversation_context: str,
    dialect: str,
) -> str:
    return (
        "The previous SQL passed read-only validation but failed when executed.\n"
        "Repair the SQL only if you can do so from the provided metadata. "
        "Keep the user's original intent. Do not add new business assumptions. "
        "If the safe repair is unclear, return sql as null.\n\n"
        f"User question:\n{question}\n\n"
        f"SQL dialect:\n{dialect}\n\n"
        f"Failed SQL:\n{failed_sql}\n\n"
        f"Execution error:\n{execution_error}\n\n"
        f"Schema metadata:\n{schema_context}\n\n"
        f"Routine metadata:\n{routine_context}\n\n"
        f"Relevant memory examples:\n{memory_context}\n\n"
        f"Recent conversation context:\n{conversation_context}\n\n"
        "Return only one JSON object with sql, confidence, and explanation."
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
                    "tables_used": sorted(
                        _referenced_table_names(
                            match.candidate.sql,
                            get_sqlglot_dialect(
                                match.candidate.database_provider_type
                            ),
                        )
                    ),
                    "columns_used": sorted(
                        _referenced_column_names(
                            match.candidate.sql,
                            get_sqlglot_dialect(
                                match.candidate.database_provider_type
                            ),
                        )
                    ),
                    "join_hints": _join_hints(
                        match.candidate.sql,
                        get_sqlglot_dialect(
                            match.candidate.database_provider_type
                        ),
                    ),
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
                "If strategy.action is adapt_top_sql, use the top approved_sql "
                "as the primary starting point instead of generating from scratch. "
                "Change only filters, grouping, selected columns, ordering, or "
                "limits required by the current question and metadata. If "
                "strategy.action is "
                "example_guided_generation, use the examples as patterns and "
                "generate SQL from the provided metadata."
            ),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def serialize_memory_strategy_metadata(
    memory_retrieval: QueryMemoryRetrievalResult,
    *,
    dialect: str,
    required_table_sources: Mapping[str, Sequence[str]],
    generated_sql: str | None = None,
) -> dict[str, object]:
    """Serialize trace metadata for approved-memory SQL reuse strategy."""

    prompt_matches = [
        match
        for match in memory_retrieval.matches
        if match.schema_hash_matches is not False
    ]
    if not prompt_matches:
        return {
            "action": "none",
            "adapted_from_memory_id": None,
            "top_similarity_score": None,
            "memory_sql_reused": False,
            "memory_tables_added_to_schema_context": [],
        }
    top_match = prompt_matches[0]
    action = (
        "adapt_top_sql"
        if top_match.score >= memory_retrieval.strong_similarity
        else "example_guided_generation"
    )
    memory_tables = sorted(
        table_name
        for table_name, sources in required_table_sources.items()
        if "memory" in sources
    )
    return {
        "action": action,
        "adapted_from_memory_id": str(top_match.candidate.id)
        if action == "adapt_top_sql"
        else None,
        "top_similarity_score": top_match.score,
        "memory_sql_reused": _sql_equivalent_text(
            generated_sql,
            top_match.candidate.sql,
        ),
        "memory_tables_added_to_schema_context": memory_tables,
        "tables_used": sorted(_referenced_table_names(top_match.candidate.sql, dialect)),
        "columns_used": sorted(_referenced_column_names(top_match.candidate.sql, dialect)),
    }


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


def _required_schema_table_sources(
    *,
    conversation_messages: list[ChatMessage],
    memory_retrieval: QueryMemoryRetrievalResult,
    dialect: str,
) -> dict[str, tuple[str, ...]]:
    """Return schema tables that should be included from context or memory."""

    table_sources: dict[str, set[str]] = {}
    for table_name in _conversation_referenced_table_names(
        conversation_messages,
        dialect=dialect,
    ):
        table_sources.setdefault(table_name, set()).add("conversation")
    for table_name in _strong_memory_referenced_table_names(
        memory_retrieval,
        dialect=dialect,
    ):
        table_sources.setdefault(table_name, set()).add("memory")
    return {
        table_name: tuple(sorted(sources))
        for table_name, sources in table_sources.items()
    }


def _conversation_referenced_table_names(
    messages: list[ChatMessage],
    *,
    dialect: str,
) -> set[str]:
    """Extract previous assistant SQL table references for follow-up questions."""

    table_names: set[str] = set()
    for message in messages:
        metadata = message.metadata_json
        sql_generation = metadata.get("sql_generation")
        if not isinstance(sql_generation, dict):
            continue
        sql = sql_generation.get("sql")
        if not isinstance(sql, str):
            continue
        table_names.update(_referenced_table_names(sql, dialect))
    return table_names


def _strong_memory_referenced_table_names(
    memory_retrieval: QueryMemoryRetrievalResult,
    *,
    dialect: str,
) -> set[str]:
    """Extract table references from strong compatible approved memory SQL."""

    table_names: set[str] = set()
    for match in memory_retrieval.matches:
        if match.schema_hash_matches is False:
            continue
        if match.score < memory_retrieval.strong_similarity:
            continue
        table_names.update(_referenced_table_names(match.candidate.sql, dialect))
    return table_names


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
        payload = json.loads(_extract_json_object_text(content))
    except json.JSONDecodeError as error:
        sql_text = _extract_sql_text_response(content)
        if sql_text is None:
            raise ValueError("Response was not valid JSON.") from error
        return SQLGenerationDraft(
            sql=sql_text,
            confidence=None,
            explanation="Provider returned SQL text instead of JSON.",
        )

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
        separators=(",", ":"),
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
                response_format=_json_response_format_for_connection(
                    llm_connection,
                    settings,
                ),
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
        payload = json.loads(_extract_json_object_text(content))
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
    required_table_sources: Mapping[str, Sequence[str]] | None = None,
) -> SchemaPromptContext:
    """Build prompt schema context with trace-safe selection metadata."""

    required_table_sources = required_table_sources or {}
    selector_used = selected_table_names is not None and not expanded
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
    table_limit = (
        EXPANDED_SQL_GENERATION_SCHEMA_TABLES
        if expanded
        else len(schema.tables)
        if mode == "full"
        else MAX_SQL_GENERATION_SCHEMA_TABLES
    )
    selected_tables, added_sources = _include_required_schema_tables(
        schema,
        selected_tables,
        required_table_sources,
        table_limit=table_limit,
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
    selection_sources = ["question"] if mode != "full" else ["full_schema"]
    if selector_used:
        selection_sources.append("llm_selector")
    selection_sources.extend(added_sources)
    selection_sources = sorted(set(selection_sources))
    selection = {
        "mode": mode,
        "table_count": len(selected_tables),
        "total_table_count": len(schema.tables),
        "selected_tables": selected_table_names,
        "omitted_table_count": omitted_table_count,
        "available_table_count": len(schema.tables),
        "omitted_detailed_table_count": omitted_table_count,
        "selection_confidence": confidence,
        "selection_sources": selection_sources,
    }
    payload = {
        "selection": selection,
        "available_tables": [
            {
                "name": _sanitize_prompt_text(table.name),
                "column_count": len(table.columns),
                "columns": _compact_available_columns(table),
                "primary_key_columns": _sanitize_prompt_text_list(table.primary_key_columns),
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
        "tables": tables,
    }
    return SchemaPromptContext(
        context=json.dumps(payload, sort_keys=True, separators=(",", ":")),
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


def _compact_available_columns(table: DatabaseTableMetadata) -> list[str]:
    """Return compact column catalog entries for global schema awareness."""

    return [
        f"{_sanitize_prompt_text(column.name)}:{_column_type_family(column.data_type)}"
        for column in table.columns
    ]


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


def _include_required_schema_tables(
    schema: DatabaseSchemaMetadata,
    selected_tables: list[DatabaseTableMetadata],
    required_table_sources: Mapping[str, Sequence[str]],
    *,
    table_limit: int,
) -> tuple[list[DatabaseTableMetadata], list[str]]:
    """Add conversation or memory tables to selected schema context."""

    if not required_table_sources:
        return selected_tables, []

    schema_table_names = {table.name for table in schema.tables}
    required_names = {
        table_name
        for table_name in required_table_sources
        if table_name in schema_table_names
    }
    if not required_names:
        return selected_tables, []

    selected_names = {table.name for table in selected_tables}
    selected_names.update(required_names)
    neighbor_names: set[str] = set()
    added_sources = {
        source
        for table_name in required_names
        for source in required_table_sources.get(table_name, ())
    }
    for table in schema.tables:
        if table.name in required_names:
            for foreign_key in table.foreign_keys:
                if foreign_key.referred_table in schema_table_names:
                    neighbor_name = foreign_key.referred_table
                    selected_names.add(neighbor_name)
                    neighbor_names.add(neighbor_name)
                    added_sources.add("fk_neighbor")
        if any(
            foreign_key.referred_table in required_names
            for foreign_key in table.foreign_keys
        ):
            selected_names.add(table.name)
            neighbor_names.add(table.name)
            added_sources.add("fk_neighbor")

    ordered_tables: list[DatabaseTableMetadata] = []
    existing_names: set[str] = set()
    priority_groups = (
        required_names,
        neighbor_names,
        {table.name for table in selected_tables if table.name in selected_names},
        selected_names,
    )
    for priority_names in priority_groups:
        for table in schema.tables:
            if table.name not in priority_names or table.name in existing_names:
                continue
            ordered_tables.append(table)
            existing_names.add(table.name)
            if len(ordered_tables) >= table_limit:
                return ordered_tables, sorted(added_sources)
    return ordered_tables[:table_limit], sorted(added_sources)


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


def _column_type_family(data_type: str) -> str:
    """Return a compact type family for global schema catalog prompts."""

    normalized_type = data_type.casefold()
    numeric_terms = ("int", "decimal", "numeric", "real", "float", "double", "money")
    if any(term in normalized_type for term in numeric_terms):
        return "numeric"
    if any(term in normalized_type for term in ("date", "time", "year")):
        return "temporal"
    if any(term in normalized_type for term in ("bool", "bit")):
        return "boolean"
    if any(term in normalized_type for term in ("char", "text", "uuid", "json", "xml")):
        return "text"
    return "other"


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


def _referenced_column_names(sql: str, dialect: str) -> set[str]:
    try:
        expression = sqlglot.parse_one(sql, read=dialect)
    except ParseError:
        return set()
    return {
        str(column.name)
        for column in expression.find_all(exp.Column)
        if column.name
    }


def _join_hints(sql: str, dialect: str) -> list[str]:
    """Return compact join/table hints from a SQL statement."""

    table_names = sorted(_referenced_table_names(sql, dialect))
    if len(table_names) < 2:
        return []
    return [" -> ".join(table_names)]


def _sql_equivalent_text(left: str | None, right: str | None) -> bool:
    if not left or not right:
        return False
    return " ".join(left.casefold().split()) == " ".join(right.casefold().split())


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
            timeout_seconds=settings.query_execution_timeout_seconds,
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
    # Only an unknown base table is reliable enough to retry/block on: a table is
    # either in the schema or it is not. Column- and alias-level resolution depends
    # on full SQL semantics (CTE aliases, derived tables, window aliases, star
    # expansion) that the deterministic heuristic cannot fully parse, so those
    # warnings stay advisory and the database remains the authority at execution.
    return [
        warning
        for warning in warnings
        if warning.startswith("Unknown table referenced:")
    ]


def _warning_referenced_table_names(warnings: list[str]) -> set[str]:
    """Extract table names from schema-reference warnings for retry context."""

    table_names: set[str] = set()
    prefixes = (
        "Unknown table referenced:",
        "Unknown table or alias referenced for column:",
    )
    for warning in warnings:
        for prefix in prefixes:
            if not warning.startswith(prefix):
                continue
            value = warning.removeprefix(prefix).strip()
            table_name = value.split(".", 1)[0].strip()
            if table_name:
                table_names.add(table_name)
    return table_names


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
    request_metadata: dict[str, object] | None = None,
) -> None:
    """Record a secretless LLM usage event when platform persistence is available."""

    if platform_session is None:
        return
    metadata: dict[str, object] = {
        "provider_type": llm_connection.provider_type.value,
        "model": llm_connection.default_model,
        "latency_ms": max(round((perf_counter() - started_at) * 1000), 0),
    }
    if request_metadata:
        metadata.update(request_metadata)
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
        duration_ms=cast(int, metadata["latency_ms"]),
        status=status,
        error_code=error_code,
        metadata=metadata,
    )


def _llm_request_usage_metadata(
    llm_connection: LLMProviderConnection,
    *,
    response_format: str | None,
    max_tokens: int | None,
    timeout_seconds: float | None,
) -> dict[str, object]:
    """Return secretless LLM request shape metadata for usage events."""

    metadata: dict[str, object] = {
        "provider_type": llm_connection.provider_type.value,
        "model": llm_connection.default_model,
        "response_format": response_format or "text",
    }
    if max_tokens is not None:
        metadata["max_tokens"] = max_tokens
    if timeout_seconds is not None:
        metadata["timeout_seconds"] = timeout_seconds
    return metadata


def _json_response_format_for_connection(
    llm_connection: LLMProviderConnection,
    settings: Settings,
) -> str | None:
    """Return JSON mode only when the provider should receive response_format."""

    if (
        llm_connection.provider_type == LLMProviderType.OPENAI_COMPATIBLE
        and not settings.openai_compatible_json_mode_enabled
    ):
        return None
    return "json"


def _remaining_pipeline_timeout_seconds(
    pipeline_started_at: float,
    settings: Settings,
    *,
    stage_cap_seconds: float,
    reserve_seconds: float = 0.0,
) -> float | None:
    """Return a bounded stage timeout from the remaining pipeline budget."""

    elapsed_seconds = perf_counter() - pipeline_started_at
    remaining_seconds = (
        settings.query_pipeline_timeout_seconds - elapsed_seconds - reserve_seconds
    )
    if remaining_seconds < MIN_LLM_STAGE_TIMEOUT_SECONDS:
        return None
    return round(min(stage_cap_seconds, remaining_seconds), 3)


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


_REASONING_LEAK_MARKERS = (
    "we need",
    "we should",
    "we can",
    "we must",
    "the user asks",
    "the user wants",
    "let me",
    "let's",
    "i need to",
    "i should",
    "i will",
    "i must",
    "need to mention",
    "need mention",
    "row_limit",
    "row_count",
    "finish_reason",
)


def _looks_like_reasoning_leak(answer: str) -> bool:
    """Detect chain-of-thought or meta-commentary leaking into the answer text."""

    lowered = answer.lower()
    if any(marker in lowered for marker in _REASONING_LEAK_MARKERS):
        return True
    # A synthesized answer is 1-3 sentences; anything far longer is model rambling.
    return len(answer) > 900


def _extract_json_object_text(content: str) -> str:
    stripped = _strip_json_fence(content)
    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped
    # Reasoning models emit their final JSON after long thinking text, so prefer
    # the last balanced object that parses as a JSON object over the first one.
    for candidate in reversed(_extract_balanced_json_objects(stripped)):
        try:
            if isinstance(json.loads(candidate), dict):
                return candidate
        except json.JSONDecodeError:
            continue
    return _extract_balanced_json_object(stripped) or stripped


def _extract_sql_text_response(content: str) -> str | None:
    """Extract a direct SQL response when a provider ignores the JSON contract."""

    stripped = dedent(content).strip()
    fence_match = re.search(
        r"```(?:sql)?\s*(?P<sql>.*?)```",
        stripped,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if fence_match:
        stripped = dedent(fence_match.group("sql")).strip()
    match = re.search(r"\b(?:SELECT|WITH)\b", stripped, flags=re.IGNORECASE)
    if match is None:
        return None
    sql = dedent(stripped[match.start() :]).strip()
    semicolon_index = sql.find(";")
    if semicolon_index >= 0:
        sql = sql[: semicolon_index + 1]
    sql = sql.strip()
    if not sql:
        return None
    return sql


def _extract_balanced_json_object(value: str) -> str | None:
    objects = _extract_balanced_json_objects(value)
    return objects[0] if objects else None


def _extract_balanced_json_objects(value: str) -> list[str]:
    """Return every top-level balanced ``{...}`` substring in order."""

    objects: list[str] = []
    depth = 0
    in_string = False
    is_escaped = False
    start_index = -1
    for index, character in enumerate(value):
        if in_string:
            if is_escaped:
                is_escaped = False
            elif character == "\\":
                is_escaped = True
            elif character == '"':
                in_string = False
            continue
        if character == '"':
            in_string = True
        elif character == "{":
            if depth == 0:
                start_index = index
            depth += 1
        elif character == "}" and depth > 0:
            depth -= 1
            if depth == 0:
                objects.append(value[start_index : index + 1])
    return objects


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return cast(float | None, None)
