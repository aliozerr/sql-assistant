from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from textwrap import dedent
from time import perf_counter
from typing import cast

from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import (
    LLMClientError,
    send_chat_request,
)
from sql_assistant.llm.json_extraction import extract_json_object_text
from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMChatResult,
    LLMMessage,
    LLMUsageMetadata,
)
from sql_assistant.platform.governance.data_access_policy_service import (
    POLICY_STATUS_NOT_APPLICABLE,
    DataAccessPolicyDecision,
    DataAccessPromptProjection,
    evaluate_data_access_policy,
    project_schema_for_data_access_policy,
    serialize_data_access_policy_metadata,
    serialize_data_access_prompt_projection,
)
from sql_assistant.platform.memory.query_memory_context_service import (
    _required_schema_table_sources,
    serialize_conversation_context_metadata,
    serialize_memory_context,
    serialize_memory_retrieval_metadata,
    serialize_memory_strategy_metadata,
)
from sql_assistant.platform.memory.query_memory_retrieval_service import (
    QueryMemoryRetrievalResult,
    retrieve_approved_query_memories,
)
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseRoutinesMetadata,
    DatabaseSchemaMetadata,
    try_discover_database_routines,
    try_discover_database_schema,
)
from sql_assistant.platform.metadata.routine_snapshot_service import (
    create_database_routine_snapshot,
    deserialize_database_routines_metadata,
    get_latest_database_routine_snapshot,
)
from sql_assistant.platform.metadata.schema_snapshot_service import (
    create_database_schema_snapshot,
    deserialize_database_schema_metadata,
    get_latest_database_schema_snapshot,
)
from sql_assistant.platform.models import (
    ChatMessage,
    ChatMessageRole,
    ChatSession,
    DatabaseConnection,
    LLMProviderConnection,
    UsageEventStatus,
    UsageOperationType,
    User,
)
from sql_assistant.platform.observability.product_signal_service import (
    record_policy_denial,
    record_repair_pair,
)
from sql_assistant.platform.observability.usage_event_service import create_usage_event
from sql_assistant.platform.query.answer_rendering import (
    DEFAULT_RESPONSE_LANGUAGE,
    normalize_response_language,
    render_fast_path_answer,
    render_language_directive,
)
from sql_assistant.platform.query.answer_synthesis_service import (
    ANSWER_SYNTHESIS_SYSTEM_PROMPT,
    _looks_like_reasoning_leak,
    _with_truncation_notice,
    render_answer_synthesis_prompt,
)
from sql_assistant.platform.query.conversation_context_service import (
    build_recent_conversation_context,
    serialize_conversation_context,
)
from sql_assistant.platform.query.followup_suggestion_service import (
    FollowupSuggestionContext,
    FollowupSuggestionResult,
    build_followup_schema_tables,
    run_followup_suggestions,
    serialize_followup_suggestion_metadata,
    skipped_followup_suggestions,
)
from sql_assistant.platform.query.governed_query_service import (
    GovernedQueryPolicyError,
    GovernedQuerySafetyError,
    GovernedQueryValidationError,
    execute_governed_readonly_query,
)
from sql_assistant.platform.query.llm_judge_service import (
    LLMJudgeContext,
    LLMJudgeResult,
    run_llm_judge,
    serialize_llm_judge_metadata,
)
from sql_assistant.platform.query.prompt_security import harden_system_prompt
from sql_assistant.platform.query.quality_judge_service import (
    evaluate_deterministic_quality,
    serialize_quality_judge_metadata,
)
from sql_assistant.platform.query.query_coverage_service import evaluate_result_coverage
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    ReadOnlyQueryExecutionResult,
    execute_readonly_query,
)
from sql_assistant.platform.query.query_llm_support import (
    LLMChatSender,
    _json_response_format_for_connection,
    _optional_float,
    _safe_llm_error_detail,
    resolve_llm_stage_timeout_seconds,
    resolve_pipeline_timeout_seconds,
)
from sql_assistant.platform.query.query_safety_service import (
    QuerySafetyCheckResult,
    evaluate_generated_sql_safety,
    serialize_query_safety_metadata,
)
from sql_assistant.platform.query.query_schema_context_service import (
    build_schema_prompt_context,
    run_schema_context_selector,
    serialize_routine_context,
    serialize_schema_context_selector_metadata,
    serialize_schema_hash_context,
    strip_schema_sample_values,
)
from sql_assistant.platform.query.query_sql_analysis import (
    get_sqlglot_dialect,
)
from sql_assistant.platform.query.visualization_service import (
    VisualizationPlan,
    VisualizationPlannerContext,
    run_visualization_planner,
    skipped_visualization_plan,
)
from sql_assistant.prompts import PromptName, render_prompt
from sql_assistant.sql.validator import validate_readonly_sql

SQL_GENERATION_SYSTEM_PROMPT = harden_system_prompt(
    "Return only a JSON object with sql, confidence, and explanation fields."
)
SQL_REPAIR_SYSTEM_PROMPT = harden_system_prompt(
    "Repair one failed read-only SQL query. Return only a JSON object with sql, "
    "confidence, and explanation fields."
)

# Prompt directive offered to the generator when clarification is available. It
# describes the alternative response shape and keeps the bar high so the fast
# path for ordinary questions is not degraded. Braces are single here because the
# whole value is substituted into the (already ``str.format``-ed) template.
CLARIFICATION_AVAILABLE_DIRECTIVE = (
    "\nClarification option:\n"
    "- Prefer answering when a reasonable default exists: pick the most literal "
    "interpretation and state the assumption in `explanation` instead of asking.\n"
    "- Only when the request cannot be answered without guessing between "
    "materially different interpretations (for example an unresolved date column, "
    "metric, or entity with no reasonable default), you may return a single "
    "clarifying question INSTEAD of SQL.\n"
    "- To clarify, return exactly this shape and no SQL: "
    '{"needs_clarification":true,"question":"one short specific question",'
    '"reason":"why the request is ambiguous"}\n'
    "- Never ask more than one question and never clarify when you can answer.\n"
    "- If the question refers to an entity from a previous result (for example "
    "'bu film', 'o müşteri', 'that order') and the referent cannot be resolved "
    "from the conversation context, ask a clarification — NEVER invent "
    "identifiers such as a specific id.\n"
)
# Directive used on the turn immediately after a clarification: the one-round
# guard forbids a second clarifying question so the thread cannot loop.
CLARIFICATION_BLOCKED_DIRECTIVE = (
    "\nClarification is not available for this question: you already asked one "
    "clarifying question in this thread. Use the recent conversation (including the "
    "user's answer) to produce your best-effort SQL now with the most reasonable "
    "default interpretation, and state any assumption in `explanation`.\n"
)


@dataclass(frozen=True)
class SQLClarificationRequest:
    """A single clarifying question the model may return instead of SQL."""

    question: str
    reason: str | None


@dataclass(frozen=True)
class SQLGenerationDraft:
    """Structured SQL generation fields returned by an LLM.

    A draft is either an SQL draft (``sql`` populated or explicitly null) or a
    clarification request (``clarification`` populated); the two shapes are
    mutually exclusive in the pipeline's primary generation path.
    """

    sql: str | None
    confidence: float | None
    explanation: str
    clarification: SQLClarificationRequest | None = None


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
    data_access_policy: DataAccessPolicyDecision
    execution: ReadOnlyQueryExecutionResult | None
    llm_result: LLMChatResult
    request_metadata: dict[str, object | None]


DEFAULT_QUERY_ROW_LIMIT = 20
MAX_QUERY_ROW_LIMIT = 100
DEFAULT_QUERY_TIMEOUT_SECONDS = 10
MIN_LLM_STAGE_TIMEOUT_SECONDS = 0.25


def _llm_request_messages(
    *,
    system_prompt: str,
    user_prompt: str,
    llm_connection: LLMProviderConnection,
) -> list[LLMMessage]:
    """Keep trusted instructions separate from provider-bound untrusted context."""

    del llm_connection
    return [
        LLMMessage(role="system", content=system_prompt),
        LLMMessage(role="user", content=user_prompt),
    ]


def _emit_phase(on_phase: Callable[[str], None] | None, phase: str) -> None:
    """Notify the optional progress callback that a pipeline phase has started."""

    if on_phase is not None:
        on_phase(phase)


def _evaluate_data_access_policy_stage(
    *,
    platform_session: Session | None,
    user: User | None,
    database_connection: DatabaseConnection,
    sql: str,
    dialect: str,
    schema: DatabaseSchemaMetadata | None,
) -> DataAccessPolicyDecision:
    """Evaluate connection policy rules when platform persistence is available.

    Offline evaluation runs (no platform session) have no policy store to
    consult, so the stage reports ``not_applicable`` exactly as a connection
    without rules would.
    """

    if platform_session is None:
        return DataAccessPolicyDecision(status=POLICY_STATUS_NOT_APPLICABLE)
    return evaluate_data_access_policy(
        platform_session,
        user=user,
        workspace=database_connection.workspace,
        database_connection=database_connection,
        sql=sql,
        dialect=dialect,
        schema=schema,
    )


def _policy_denied_result(
    *,
    policy_decision: DataAccessPolicyDecision,
    base_metadata: dict[str, object],
    sql: str,
    sql_hash: str,
    draft: SQLGenerationDraft,
    question: str,
    query_safety: QuerySafetyCheckResult,
    memory_retrieval: QueryMemoryRetrievalResult,
    schema_retry_metadata: dict[str, object],
    platform_session: Session | None,
    user: User | None,
    chat_session: ChatSession | None,
    llm_connection: LLMProviderConnection,
    database_connection: DatabaseConnection,
    sql_generation_started_at: float,
    llm_result: LLMChatResult,
    sql_generation_request_metadata: dict[str, object],
) -> QueryPipelineSkeletonResult:
    """Build the fail-closed pipeline result for a policy-denied statement.

    The statement never reaches (or, on the repair path, never surfaces from)
    the database: metadata records ``sql_execution_status: "not_started"`` and
    the assistant explains the denial using the first violation.
    """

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
        error_code="policy_denied",
        request_metadata=sql_generation_request_metadata,
    )
    if platform_session is not None:
        record_policy_denial(
            platform_session,
            workspace=database_connection.workspace,
            user=user,
            surface="chat_pipeline",
            rule_count=policy_decision.rule_count,
            violation_count=len(policy_decision.violations),
        )
    quality_judge = evaluate_deterministic_quality(
        question=question,
        sql=sql,
        validation_passed=True,
        query_safety=query_safety,
        execution_status="not_started",
        memory_retrieval=memory_retrieval,
    )
    violation_summary = (
        policy_decision.violations[0]
        if policy_decision.violations
        else "The statement is not permitted for your role."
    )
    return QueryPipelineSkeletonResult(
        assistant_content=(
            "This query was blocked by the workspace data access policy. "
            f"{violation_summary}"
        ),
        metadata={
            **base_metadata,
            "query_pipeline_status": "policy_denied",
            "sql_generation": {
                "sql": sql,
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
            "sql_execution_status": "not_started",
        },
    )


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
    response_language: str | None = None,
    memory_context_enabled: bool = True,
    send_llm_chat: LLMChatSender = send_chat_request,
    on_phase: Callable[[str], None] | None = None,
) -> QueryPipelineSkeletonResult:
    """Generate, validate, and safely execute bounded read-only SQL."""

    pipeline_started_at = perf_counter()
    pipeline_timeout_seconds = resolve_pipeline_timeout_seconds(
        settings,
        llm_connection.provider_type,
    )
    response_language_setting = _resolve_response_language_setting(
        response_language,
        database_connection,
    )
    _emit_phase(on_phase, "schema")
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

    prompt_projection = _project_llm_prompt_schema(
        platform_session=platform_session,
        user=user,
        database_connection=database_connection,
        schema=schema,
    )
    prompt_schema = prompt_projection.schema
    workspace = database_connection.workspace
    share_schema_samples = workspace.llm_schema_sample_sharing_enabled
    share_query_results = workspace.llm_result_sharing_enabled
    restrict_conversation_context = (
        prompt_projection.restrict_related_context or not share_query_results
    )
    if not share_schema_samples:
        prompt_schema = strip_schema_sample_values(prompt_schema)
    prompt_routines = (
        None if prompt_projection.restrict_related_context else routines
    )
    base_metadata["data_access_prompt_projection"] = (
        serialize_data_access_prompt_projection(prompt_projection)
    )
    base_metadata["llm_data_sharing"] = {
        "schema_samples": share_schema_samples,
        "query_results": share_query_results,
        "query_memory_embeddings": (
            workspace.query_memory_embedding_sharing_enabled
        ),
    }
    dialect = get_sqlglot_dialect(database_connection.provider_type)
    selector_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        pipeline_timeout_seconds=pipeline_timeout_seconds,
        stage_cap_seconds=resolve_llm_stage_timeout_seconds(
            settings,
            llm_connection.provider_type,
            settings.schema_context_selector_timeout_seconds,
        ),
    )
    selector_result = run_schema_context_selector(
        question=question,
        database_connection=database_connection,
        schema=prompt_schema,
        routines=prompt_routines,
        llm_connection=llm_connection,
        settings=settings,
        timeout_seconds=selector_timeout or 0,
        send_llm_chat=send_llm_chat,
    )
    base_metadata["schema_context_selector"] = serialize_schema_context_selector_metadata(
        selector_result
    )
    _emit_phase(on_phase, "memory")
    memory_retrieval = _retrieve_memory_context(
        platform_session,
        database_connection,
        question,
        settings,
        user=user,
        chat_session=chat_session,
        schema_hash=schema_hash,
        enabled=memory_context_enabled,
    )
    if prompt_projection.restrict_related_context:
        memory_retrieval = _policy_filtered_memory_retrieval(memory_retrieval)
    base_metadata["memory_retrieval"] = serialize_memory_retrieval_metadata(memory_retrieval)
    required_table_sources = _required_schema_table_sources(
        conversation_messages=[]
        if restrict_conversation_context
        else conversation_messages or [],
        memory_retrieval=memory_retrieval,
        dialect=dialect,
    )
    base_metadata["memory_strategy"] = serialize_memory_strategy_metadata(
        memory_retrieval,
        dialect=dialect,
        required_table_sources=required_table_sources,
    )
    schema_prompt_context = build_schema_prompt_context(
        prompt_schema,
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
    conversation_context = build_recent_conversation_context(
        []
        if restrict_conversation_context
        else conversation_messages or []
    )
    base_metadata["conversation_context"] = serialize_conversation_context_metadata(
        conversation_context
    )
    memory_context = serialize_memory_context(memory_retrieval)
    conversation_context_text = serialize_conversation_context(conversation_context)
    # One-round guard: a clarification is offered at most once per thread. When the
    # previous assistant turn already asked one, the generator must produce
    # best-effort SQL this turn instead of clarifying again — no clarification loops.
    clarification_blocked_by_guard = _previous_assistant_message_is_clarification(
        conversation_messages or []
    )
    clarification_available = (
        settings.clarification_enabled and not clarification_blocked_by_guard
    )
    prompt = render_sql_generation_prompt(
        question=question,
        database_connection=database_connection,
        schema=prompt_schema,
        routines=(
            prompt_routines if settings.sql_generation_include_routine_context else None
        ),
        memory_context=memory_context,
        conversation_context=conversation_context_text,
        selected_schema_table_names=selector_result.table_names
        if selector_result.status == "used"
        else None,
        required_schema_table_sources=required_table_sources,
        clarification_directive=_clarification_prompt_directive(
            enabled=settings.clarification_enabled,
            blocked_by_guard=clarification_blocked_by_guard,
        ),
        response_language=response_language_setting,
    )

    sql_generation_response_format = _json_response_format_for_connection(
        llm_connection,
        settings,
    )
    sql_generation_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        pipeline_timeout_seconds=pipeline_timeout_seconds,
        stage_cap_seconds=resolve_llm_stage_timeout_seconds(
            settings,
            llm_connection.provider_type,
            settings.sql_generation_timeout_seconds,
        ),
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
    _emit_phase(on_phase, "sql_generation")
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

    if draft.clarification is not None and clarification_available:
        # Genuinely ambiguous question: surface the single clarifying question and
        # stop before validation/safety/execution/visualization/follow-ups. The
        # user's next message resolves it on the following turn. The SQL-generation
        # call itself succeeded, so record it as a successful usage event; the
        # truthful pipeline status is carried in metadata and the audit log.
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
        _emit_phase(on_phase, "clarification")
        return QueryPipelineSkeletonResult(
            assistant_content=draft.clarification.question,
            metadata={
                **base_metadata,
                "query_pipeline_status": "needs_clarification",
                "clarification": {
                    "question": draft.clarification.question,
                    "reason": draft.clarification.reason,
                },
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
            prompt_schema,
            question=question,
            expanded=True,
            required_table_sources=retry_required_table_sources,
        )
        base_metadata["schema_context"] = expanded_schema_prompt_context.metadata
        schema_context = expanded_schema_prompt_context.context
        retry_prompt = render_sql_generation_prompt(
            question=question,
            database_connection=database_connection,
            schema=prompt_schema,
            routines=(
                prompt_routines
                if settings.sql_generation_include_routine_context
                else None
            ),
            memory_context=memory_context,
            conversation_context=conversation_context_text,
            expanded_schema_context=True,
            required_schema_table_sources=retry_required_table_sources,
            response_language=response_language_setting,
        )
        sql_generation_timeout = _remaining_pipeline_timeout_seconds(
            pipeline_started_at,
            pipeline_timeout_seconds=pipeline_timeout_seconds,
            stage_cap_seconds=resolve_llm_stage_timeout_seconds(
                settings,
                llm_connection.provider_type,
                settings.sql_generation_timeout_seconds,
            ),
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
    # Last gate before the database: deny-based table/column policies. The
    # decision lands in base_metadata so every downstream return carries it.
    policy_decision = _evaluate_data_access_policy_stage(
        platform_session=platform_session,
        user=user,
        database_connection=database_connection,
        sql=validated_sql,
        dialect=dialect,
        schema=schema,
    )
    base_metadata["data_access_policy"] = serialize_data_access_policy_metadata(
        policy_decision
    )
    if policy_decision.is_denied:
        return _policy_denied_result(
            policy_decision=policy_decision,
            base_metadata=base_metadata,
            sql=validated_sql,
            sql_hash=sql_hash,
            draft=draft,
            question=question,
            query_safety=query_safety,
            memory_retrieval=memory_retrieval,
            schema_retry_metadata=schema_retry_metadata,
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            sql_generation_started_at=sql_generation_started_at,
            llm_result=llm_result,
            sql_generation_request_metadata=sql_generation_request_metadata,
        )
    _emit_phase(on_phase, "executing")
    try:
        governed_result = execute_governed_readonly_query(
            platform_session,
            user=user,
            workspace=database_connection.workspace if platform_session is not None else None,
            database_connection=database_connection,
            settings=settings,
            sql=validated_sql,
            dialect=dialect,
            schema=schema,
            row_limit=row_limit_decision.row_limit,
            timeout_seconds=settings.query_execution_timeout_seconds,
            execute_query=execute_readonly_query,
        )
        execution = governed_result.execution
    except ReadOnlyQueryExecutionError as error:
        repair_result = _attempt_execution_repair(
            platform_session=platform_session,
            user=user,
            question=question,
            failed_sql=validated_sql,
            execution_error=error,
            schema_context=schema_context,
            schema=schema,
            routine_context=serialize_routine_context(
                prompt_routines,
                question=question,
            )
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
            llm_result = repair_result.llm_result
            sql_hash = hash_sql(cast(str, draft.sql))
            sql_generation_request_metadata = repair_result.request_metadata
            # The repair helper runs the complete gate before execution. A
            # denied repair therefore has no result rows, even transiently.
            policy_decision = repair_result.data_access_policy
            base_metadata["data_access_policy"] = (
                serialize_data_access_policy_metadata(policy_decision)
            )
            if policy_decision.is_denied:
                _record_repair_pair_signal(
                    platform_session=platform_session,
                    database_connection=database_connection,
                    user=user,
                    failed_sql=validated_sql,
                    error=error,
                    repaired_sql=cast(str, draft.sql),
                    repaired_sql_hash=sql_hash,
                    succeeded=False,
                )
                return _policy_denied_result(
                    policy_decision=policy_decision,
                    base_metadata=base_metadata,
                    sql=cast(str, draft.sql),
                    sql_hash=sql_hash,
                    draft=draft,
                    question=question,
                    query_safety=query_safety,
                    memory_retrieval=memory_retrieval,
                    schema_retry_metadata=schema_retry_metadata,
                    platform_session=platform_session,
                    user=user,
                    chat_session=chat_session,
                    llm_connection=llm_connection,
                    database_connection=database_connection,
                    sql_generation_started_at=sql_generation_started_at,
                    llm_result=llm_result,
                    sql_generation_request_metadata=sql_generation_request_metadata,
                )
            repaired_execution = repair_result.execution
            if repaired_execution is None:
                raise RuntimeError(
                    "Allowed SQL repair did not produce an execution result."
                ) from error
            execution = repaired_execution
            schema_retry_metadata = {
                **schema_retry_metadata,
                "execution_repair": {
                    "attempted": True,
                    "status": "succeeded",
                },
            }
            _record_repair_pair_signal(
                platform_session=platform_session,
                database_connection=database_connection,
                user=user,
                failed_sql=validated_sql,
                error=error,
                repaired_sql=cast(str, draft.sql),
                repaired_sql_hash=sql_hash,
                succeeded=True,
            )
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
            _record_repair_pair_signal(
                platform_session=platform_session,
                database_connection=database_connection,
                user=user,
                failed_sql=validated_sql,
                error=error,
                repaired_sql=None,
                repaired_sql_hash=None,
                succeeded=False,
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
        response_language=response_language_setting,
    )
    answer_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        pipeline_timeout_seconds=pipeline_timeout_seconds,
        stage_cap_seconds=resolve_llm_stage_timeout_seconds(
            settings,
            llm_connection.provider_type,
            settings.answer_synthesis_timeout_seconds,
        ),
        reserve_seconds=0.05,
    )
    if (
        answer_timeout is None
        or not settings.answer_synthesis_llm_enabled
        or not share_query_results
    ):
        # Default fast path: skip the second LLM round-trip and answer with a
        # deterministic, value-bearing rendering of the actual result (localized to
        # the resolved response language) rather than the pre-execution explanation,
        # which only describes the query. Enable answer_synthesis_llm_enabled for a
        # dedicated LLM natural-language answer (optionally at low reasoning effort).
        answer_status = (
            "skipped_timeout_budget"
            if answer_timeout is None
            else "deterministic"
            if not settings.answer_synthesis_llm_enabled
            else "deterministic_data_sharing_disabled"
        )
        answer_content = _with_truncation_notice(
            render_fast_path_answer(
                question=question,
                columns=execution.columns,
                rows=execution.rows,
                row_count=execution.row_count,
                explanation=draft.explanation,
                response_language=response_language_setting,
            ),
            execution,
        )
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
        _emit_phase(on_phase, "visualization")
        visualization_timeout = _remaining_pipeline_timeout_seconds(
            pipeline_started_at,
            pipeline_timeout_seconds=pipeline_timeout_seconds,
            stage_cap_seconds=resolve_llm_stage_timeout_seconds(
                settings,
                llm_connection.provider_type,
                settings.visualization_planner_timeout_seconds,
            ),
        )
        visualization_plan = run_visualization_planner(
            context=VisualizationPlannerContext(
                question=question,
                sql_summary=draft.explanation,
                columns=execution.columns,
                rows=execution.rows,
            ),
            llm_connection=llm_connection,
            settings=settings,
            allow_llm_result_data=share_query_results,
            timeout_seconds=visualization_timeout or 0,
            send_llm_chat=send_llm_chat,
        )
        _emit_phase(on_phase, "followup_suggestions")
        followup_timeout = _remaining_pipeline_timeout_seconds(
            pipeline_started_at,
            pipeline_timeout_seconds=pipeline_timeout_seconds,
            stage_cap_seconds=resolve_llm_stage_timeout_seconds(
                settings,
                llm_connection.provider_type,
                settings.followup_suggestions_timeout_seconds,
            ),
        )
        followup_suggestions = _run_followup_suggestions_stage(
            question=question,
            sql_summary=draft.explanation,
            sql=generated_sql,
            schema=prompt_schema,
            execution=execution,
            llm_connection=llm_connection,
            database_connection=database_connection,
            settings=settings,
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            timeout_seconds=followup_timeout or 0,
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
                "followup_suggestions": serialize_followup_suggestion_metadata(
                    followup_suggestions
                ),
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
    _emit_phase(on_phase, "answer")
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
        followup_suggestions = skipped_followup_suggestions(
            "Answer synthesis failed; follow-up suggestions were skipped."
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
            assistant_content=_with_truncation_notice(draft.explanation, execution),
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
                "followup_suggestions": serialize_followup_suggestion_metadata(
                    followup_suggestions
                ),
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
    # Guarantee the row-limit caveat deterministically rather than relying on the
    # synthesis prompt: the notice is idempotent and only appends when the result
    # actually hit the row limit.
    answer_content = _with_truncation_notice(answer_content, execution)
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
    llm_judge_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        pipeline_timeout_seconds=pipeline_timeout_seconds,
        stage_cap_seconds=resolve_llm_stage_timeout_seconds(
            settings,
            llm_connection.provider_type,
            settings.llm_judge_timeout_seconds,
        ),
    )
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
        allow_result_data=share_query_results,
        timeout_seconds=llm_judge_timeout or 0,
        send_llm_chat=send_llm_chat,
    )
    if settings.llm_judge_enabled and share_query_results and llm_judge_timeout is not None:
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
                timeout_seconds=llm_judge_timeout,
            ),
        )

    _emit_phase(on_phase, "visualization")
    visualization_planner_started_at = perf_counter()
    visualization_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        pipeline_timeout_seconds=pipeline_timeout_seconds,
        stage_cap_seconds=resolve_llm_stage_timeout_seconds(
            settings,
            llm_connection.provider_type,
            settings.visualization_planner_timeout_seconds,
        ),
    )
    visualization_plan = run_visualization_planner(
        context=VisualizationPlannerContext(
            question=question,
            sql_summary=draft.explanation,
            columns=execution.columns,
            rows=execution.rows,
        ),
        llm_connection=llm_connection,
        settings=settings,
        allow_llm_result_data=share_query_results,
        timeout_seconds=visualization_timeout or 0,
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
                timeout_seconds=visualization_timeout,
            ),
        )

    _emit_phase(on_phase, "followup_suggestions")
    followup_timeout = _remaining_pipeline_timeout_seconds(
        pipeline_started_at,
        pipeline_timeout_seconds=pipeline_timeout_seconds,
        stage_cap_seconds=resolve_llm_stage_timeout_seconds(
            settings,
            llm_connection.provider_type,
            settings.followup_suggestions_timeout_seconds,
        ),
    )
    followup_suggestions = _run_followup_suggestions_stage(
        question=question,
        sql_summary=draft.explanation,
        sql=generated_sql,
        schema=prompt_schema,
        execution=execution,
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=platform_session,
        user=user,
        chat_session=chat_session,
        timeout_seconds=followup_timeout or 0,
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
            "llm_judge": serialize_llm_judge_metadata(llm_judge),
            "schema_retry": schema_retry_metadata,
            "visualization": visualization_plan.to_dict(),
            "followup_suggestions": serialize_followup_suggestion_metadata(
                followup_suggestions
            ),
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
    clarification_directive: str = "",
    response_language: object = DEFAULT_RESPONSE_LANGUAGE,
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
            "clarification_directive": clarification_directive,
            "response_language_directive": render_language_directive(
                response_language,
                subject="`explanation`",
            ),
        },
    )


def _attempt_execution_repair(
    *,
    platform_session: Session | None,
    user: User | None,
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
    # Repair is one more bounded generation attempt, so give it the same per-call
    # budget as initial SQL generation. The previous 1s ceiling timed out before
    # any real model could respond, leaving the repair path effectively dead.
    timeout_seconds = settings.sql_generation_timeout_seconds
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
    try:
        governed_result = execute_governed_readonly_query(
            platform_session,
            user=user,
            workspace=database_connection.workspace if platform_session is not None else None,
            database_connection=database_connection,
            settings=settings,
            sql=draft.sql,
            dialect=dialect,
            schema=schema,
            row_limit=row_limit,
            timeout_seconds=settings.query_execution_timeout_seconds,
            execute_query=execute_readonly_query,
        )
    except (GovernedQueryValidationError, GovernedQuerySafetyError):
        return None
    except GovernedQueryPolicyError as error:
        return SQLExecutionRepairResult(
            draft=draft,
            query_safety=evaluate_generated_sql_safety(
                sql=draft.sql,
                dialect=dialect,
                schema=schema,
                validation_passed=True,
            ),
            data_access_policy=error.decision,
            execution=None,
            llm_result=llm_result,
            request_metadata=request_metadata,
        )
    except ReadOnlyQueryExecutionError:
        return None
    return SQLExecutionRepairResult(
        draft=draft,
        query_safety=governed_result.query_safety,
        data_access_policy=governed_result.data_access_policy,
        execution=governed_result.execution,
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

    if payload.get("needs_clarification") is True:
        return _parse_clarification_payload(payload)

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


def _parse_clarification_payload(payload: dict[str, object]) -> SQLGenerationDraft:
    """Parse a ``needs_clarification`` response into a clarification draft.

    A clarification must carry a non-empty question; a malformed clarification
    (missing/blank question) raises ``ValueError`` so the pipeline routes it
    through the normal parse-failure error path instead of asking nothing.
    """

    question_value = payload.get("question")
    if not isinstance(question_value, str) or not question_value.strip():
        raise ValueError("Clarification response is missing a question.")
    reason_value = payload.get("reason")
    reason = (
        reason_value.strip()
        if isinstance(reason_value, str) and reason_value.strip()
        else None
    )
    return SQLGenerationDraft(
        sql=None,
        confidence=None,
        explanation=question_value.strip(),
        clarification=SQLClarificationRequest(
            question=question_value.strip(),
            reason=reason,
        ),
    )


def _previous_assistant_message_is_clarification(
    conversation_messages: Sequence[ChatMessage],
) -> bool:
    """Return whether the most recent assistant turn asked for clarification.

    Drives the one-round guard: a clarification is offered at most once per
    thread, so the turn immediately after a clarifying question never gets to ask
    another one.
    """

    for message in reversed(conversation_messages):
        if message.role is ChatMessageRole.ASSISTANT:
            return message.metadata_json.get("query_pipeline_status") == "needs_clarification"
    return False


def _resolve_response_language_setting(
    response_language: str | None,
    database_connection: DatabaseConnection,
) -> str:
    """Resolve the workspace response-language setting for this pipeline run.

    An explicit ``response_language`` (threaded from the chat route) wins.
    Otherwise fall back to the connection's workspace setting, defaulting to
    ``auto`` when it is absent or the workspace is not loadable.
    """

    if response_language is not None:
        return normalize_response_language(response_language)
    try:
        workspace = database_connection.workspace
    except Exception:  # pragma: no cover - detached/unavailable workspace
        return DEFAULT_RESPONSE_LANGUAGE
    return normalize_response_language(getattr(workspace, "response_language", None))


def _clarification_prompt_directive(*, enabled: bool, blocked_by_guard: bool) -> str:
    """Return the clarification instruction block for the generation prompt."""

    if not enabled:
        return ""
    if blocked_by_guard:
        return CLARIFICATION_BLOCKED_DIRECTIVE
    return CLARIFICATION_AVAILABLE_DIRECTIVE


def hash_sql(sql: str) -> str:
    """Return a stable hash for audit-safe SQL references."""

    return hash_text(sql)


def hash_text(value: str) -> str:
    """Return a stable SHA-256 hash for audit-safe text references."""

    return sha256(value.encode("utf-8")).hexdigest()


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
            # Table warnings already name the table (qualified as
            # ``schema.table`` when it is outside the default schema); column
            # warnings append the column, so only that last part is dropped.
            table_name = (
                value.rsplit(".", 1)[0].strip()
                if prefix.endswith("for column:")
                else value
            )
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


def _record_repair_pair_signal(
    *,
    platform_session: Session | None,
    database_connection: DatabaseConnection,
    user: User | None,
    failed_sql: str,
    error: ReadOnlyQueryExecutionError,
    repaired_sql: str | None,
    repaired_sql_hash: str | None,
    succeeded: bool,
) -> None:
    """Persist a repair-pair improvement signal when telemetry is available.

    Delegates to :func:`record_repair_pair`, which is itself a no-op when the
    workspace opt-out is off and never raises into the pipeline.
    """

    if platform_session is None:
        return
    record_repair_pair(
        platform_session,
        workspace=database_connection.workspace,
        user=user,
        failed_sql=failed_sql,
        failed_sql_hash=hash_sql(failed_sql),
        error_class=error.__class__.__name__,
        repaired_sql=repaired_sql,
        repaired_sql_hash=repaired_sql_hash,
        succeeded=succeeded,
    )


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


def _run_followup_suggestions_stage(
    *,
    question: str,
    sql_summary: str,
    sql: str,
    schema: DatabaseSchemaMetadata | None,
    execution: ReadOnlyQueryExecutionResult,
    llm_connection: LLMProviderConnection,
    database_connection: DatabaseConnection,
    settings: Settings,
    platform_session: Session | None,
    user: User | None,
    chat_session: ChatSession | None,
    timeout_seconds: float,
    send_llm_chat: LLMChatSender,
) -> FollowupSuggestionResult:
    """Run the follow-up suggester and record its usage event when it is attempted."""

    started_at = perf_counter()
    result = run_followup_suggestions(
        context=FollowupSuggestionContext(
            question=question,
            sql_summary=sql_summary,
            columns=execution.columns,
            row_count=execution.row_count,
            row_limit=execution.row_limit,
            schema_tables=build_followup_schema_tables(
                sql=sql,
                schema=schema,
                dialect=get_sqlglot_dialect(database_connection.provider_type),
            ),
        ),
        llm_connection=llm_connection,
        settings=settings,
        timeout_seconds=timeout_seconds,
        send_llm_chat=send_llm_chat,
    )
    if result.attempted:
        _record_llm_usage_event(
            platform_session=platform_session,
            user=user,
            chat_session=chat_session,
            llm_connection=llm_connection,
            database_connection=database_connection,
            operation_type=UsageOperationType.FOLLOWUP_SUGGESTIONS,
            status=_followup_suggestions_usage_status(result),
            started_at=started_at,
            usage=result.usage,
            error_code=_followup_suggestions_usage_error_code(result),
            request_metadata=_llm_request_usage_metadata(
                llm_connection,
                response_format="json",
                max_tokens=settings.followup_suggestions_max_tokens,
                timeout_seconds=timeout_seconds,
            ),
        )
    return result


def _remaining_pipeline_timeout_seconds(
    pipeline_started_at: float,
    *,
    pipeline_timeout_seconds: float,
    stage_cap_seconds: float,
    reserve_seconds: float = 0.0,
) -> float | None:
    """Return a bounded stage timeout from the remaining pipeline budget.

    ``pipeline_timeout_seconds`` is the total budget for this run, which is
    provider-aware (``local`` connections get a larger budget than cloud APIs).
    """

    elapsed_seconds = perf_counter() - pipeline_started_at
    remaining_seconds = pipeline_timeout_seconds - elapsed_seconds - reserve_seconds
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


def _followup_suggestions_usage_status(result: FollowupSuggestionResult) -> UsageEventStatus:
    if _followup_suggestions_usage_error_code(result) is not None:
        return UsageEventStatus.FAILED
    return UsageEventStatus.SUCCEEDED


def _followup_suggestions_usage_error_code(result: FollowupSuggestionResult) -> str | None:
    if result.provider_error_code is not None:
        return result.provider_error_code
    if result.status == "error":
        return "followup_suggestions_error"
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


def _project_llm_prompt_schema(
    *,
    platform_session: Session | None,
    user: User | None,
    database_connection: DatabaseConnection,
    schema: DatabaseSchemaMetadata,
) -> DataAccessPromptProjection:
    """Return the policy-authorized schema visible to provider-bound stages."""

    if platform_session is None:
        return DataAccessPromptProjection(
            schema=schema,
            status=POLICY_STATUS_NOT_APPLICABLE,
            rule_count=0,
        )
    return project_schema_for_data_access_policy(
        platform_session,
        user=user,
        workspace=database_connection.workspace,
        database_connection=database_connection,
        schema=schema,
    )


def _policy_filtered_memory_retrieval(
    retrieval: QueryMemoryRetrievalResult,
) -> QueryMemoryRetrievalResult:
    """Withhold older SQL memories when current policy rules restrict prompts."""

    return QueryMemoryRetrievalResult(
        status="policy_filtered",
        matches=[],
        top_k=retrieval.top_k,
        min_similarity=retrieval.min_similarity,
        strong_similarity=retrieval.strong_similarity,
        fallback_reason="data_access_policy",
        backend=retrieval.backend,
    )


def _retrieve_memory_context(
    platform_session: Session | None,
    database_connection: DatabaseConnection,
    question: str,
    settings: Settings,
    *,
    user: User | None,
    chat_session: ChatSession | None,
    schema_hash: str | None,
    enabled: bool = True,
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
    if not enabled:
        return QueryMemoryRetrievalResult(
            status="disabled_by_caller",
            matches=[],
            top_k=settings.query_memory_top_k,
            min_similarity=settings.query_memory_min_similarity,
            strong_similarity=settings.query_memory_strong_similarity,
            fallback_reason="evaluation_isolation",
            backend="none",
        )
    if not database_connection.workspace.query_memory_embedding_sharing_enabled:
        return QueryMemoryRetrievalResult(
            status="disabled_by_workspace",
            matches=[],
            top_k=settings.query_memory_top_k,
            min_similarity=settings.query_memory_min_similarity,
            strong_similarity=settings.query_memory_strong_similarity,
            fallback_reason="embedding_data_sharing_disabled",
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


def _extract_json_object_text(content: str) -> str:
    return extract_json_object_text(content)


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
