from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from time import perf_counter
from typing import Annotated, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.governance.data_access_policy_service import (
    serialize_data_access_policy_metadata,
)
from sql_assistant.platform.memory.query_memory_service import maybe_create_query_memory_candidate
from sql_assistant.platform.metadata.database_connection_service import (
    get_accessible_database_connection,
)
from sql_assistant.platform.metadata.llm_provider_service import get_llm_provider_connection
from sql_assistant.platform.models import (
    ChatMessage,
    ChatMessageFeedback,
    ChatMessageRole,
    ChatSession,
    DatabaseConnection,
    LLMProviderConnection,
    User,
    Workspace,
)
from sql_assistant.platform.observability.abuse_guard_service import (
    AbuseGuardError,
    require_text_within_limit,
)
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.observability.product_signal_service import (
    record_clarification_outcome,
    record_policy_denial,
    record_sql_edit_pair,
)
from sql_assistant.platform.observability.rate_limit_service import enforce_chat_rate_limit
from sql_assistant.platform.query.chat_sql_rerun_service import (
    ChatSqlRerunExecutionError,
    ChatSqlRerunPolicyDeniedError,
    ChatSqlRerunResult,
    ChatSqlRerunValidationError,
    rerun_edited_sql,
    resolve_rerun_row_limit,
)
from sql_assistant.platform.query.query_pipeline_service import (
    hash_text,
    run_sql_pipeline_skeleton,
)
from sql_assistant.platform.query.query_safety_service import serialize_query_safety_metadata
from sql_assistant.platform.schemas import (
    ChatMessageCreateRequest,
    ChatMessageFeedbackResponse,
    ChatMessageFeedbackUpsertRequest,
    ChatMessageResponse,
    ChatQuestionRequest,
    ChatQuestionResponse,
    ChatSqlRerunRequest,
    ChatSqlRerunResponse,
)
from sql_assistant.platform.workspace.chat_message_feedback_service import (
    get_chat_message_feedback,
    get_chat_message_for_feedback,
    list_chat_message_feedback_by_message_id,
    upsert_chat_message_feedback,
)
from sql_assistant.platform.workspace.chat_message_service import (
    create_chat_message,
    delete_chat_messages,
    list_chat_messages,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    get_chat_session,
)

router = APIRouter(prefix="/workspaces", tags=["chat messages"])


def to_chat_message_response(
    message: ChatMessage,
    feedback: ChatMessageFeedback | None = None,
) -> ChatMessageResponse:
    """Convert a chat message ORM model into a public response model."""

    metadata = dict(message.metadata_json)
    if feedback is not None:
        metadata["user_feedback"] = {
            "feedback_id": str(feedback.id),
            "rating": feedback.rating,
            "reason": feedback.reason,
        }

    return ChatMessageResponse(
        id=message.id,
        workspace_id=message.workspace_id,
        chat_session_id=message.chat_session_id,
        role=message.role,
        content=message.content,
        metadata=metadata,
        created_at=message.created_at,
        updated_at=message.updated_at,
    )


def to_chat_message_feedback_response(
    feedback: ChatMessageFeedback,
) -> ChatMessageFeedbackResponse:
    """Convert a feedback ORM model into a public response model."""

    return ChatMessageFeedbackResponse(
        id=feedback.id,
        workspace_id=feedback.workspace_id,
        chat_session_id=feedback.chat_session_id,
        chat_message_id=feedback.chat_message_id,
        rating=feedback.rating,
        reason=feedback.reason,
        metadata=feedback.metadata_json,
        created_at=feedback.created_at,
        updated_at=feedback.updated_at,
    )


def get_user_chat_session_or_404(
    session: Session,
    user: User,
    workspace_id: UUID,
    chat_session_id: UUID,
) -> tuple[Workspace, ChatSession]:
    """Return a workspace and user-owned chat session or raise an HTTP error."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, user)
    try:
        chat_session = get_chat_session(session, user, workspace, chat_session_id)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)

    if chat_session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session was not found.",
        )
    return workspace, chat_session


def get_feedback_target_message_or_404(
    session: Session,
    user: User,
    workspace: Workspace,
    chat_session: ChatSession,
    message_id: UUID,
) -> ChatMessage:
    """Return an assistant message target for feedback or raise an HTTP error."""

    message = get_chat_message_for_feedback(
        session,
        user,
        workspace,
        chat_session,
        message_id,
    )
    if message is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Assistant message was not found.",
        )
    return message


def build_chat_query_audit_metadata(
    *,
    user_message: ChatMessage,
    assistant_message: ChatMessage,
    llm_provider_connection_id: UUID,
    database_connection_id: UUID,
    pipeline_metadata: dict[str, object],
    query_memory_candidate_id: UUID | None = None,
) -> dict[str, object]:
    """Build secretless audit metadata for a chat query pipeline run."""

    sql_generation = pipeline_metadata.get("sql_generation")
    sql_generation_metadata = sql_generation if isinstance(sql_generation, dict) else {}
    sql_validation = pipeline_metadata.get("sql_validation")
    sql_validation_metadata = sql_validation if isinstance(sql_validation, dict) else {}
    sql_execution = pipeline_metadata.get("sql_execution")
    sql_execution_metadata = sql_execution if isinstance(sql_execution, dict) else {}
    llm_judge = pipeline_metadata.get("llm_judge")
    llm_judge_metadata = llm_judge if isinstance(llm_judge, dict) else {}
    visualization = pipeline_metadata.get("visualization")
    visualization_metadata = visualization if isinstance(visualization, dict) else {}
    data_access_policy = pipeline_metadata.get("data_access_policy")
    data_access_policy_metadata = data_access_policy if isinstance(data_access_policy, dict) else {}
    return {
        "user_message_id": str(user_message.id),
        "assistant_message_id": str(assistant_message.id),
        "llm_provider_connection_id": str(llm_provider_connection_id),
        "database_connection_id": str(database_connection_id),
        "query_pipeline_status": pipeline_metadata.get("query_pipeline_status"),
        "data_access_policy_status": data_access_policy_metadata.get("status"),
        "generated_sql_hash": sql_generation_metadata.get("sql_hash"),
        "validation_status": sql_validation_metadata.get("is_valid"),
        "execution_status": pipeline_metadata.get("sql_execution_status"),
        "duration_ms": sql_execution_metadata.get("duration_ms"),
        "row_count": sql_execution_metadata.get("row_count"),
        "llm_judge_status": llm_judge_metadata.get("status"),
        "llm_judge_score": llm_judge_metadata.get("score"),
        "llm_judge_recommended_action": llm_judge_metadata.get("recommended_action"),
        "visualization_status": visualization_metadata.get("status"),
        "visualization_chart_type": visualization_metadata.get("chart_type"),
        "visualization_confidence": visualization_metadata.get("confidence"),
        "visualization_fallback_reason": visualization_metadata.get("fallback_reason"),
        "query_memory_candidate_id": (
            str(query_memory_candidate_id) if query_memory_candidate_id is not None else None
        ),
    }


def build_public_chat_query_metadata(
    pipeline_metadata: dict[str, object],
) -> dict[str, object]:
    """Build bounded assistant trace metadata for the chat UI."""

    public_metadata = dict(pipeline_metadata)
    sql_generation = pipeline_metadata.get("sql_generation")
    if isinstance(sql_generation, dict):
        public_sql_generation = {
            "sql": sql_generation.get("sql"),
            "sql_hash": sql_generation.get("sql_hash"),
            "confidence": sql_generation.get("confidence"),
            "explanation": sql_generation.get("explanation"),
        }
        public_metadata["sql_generation"] = public_sql_generation

    sql_execution = pipeline_metadata.get("sql_execution")
    if isinstance(sql_execution, dict):
        public_metadata["sql_execution"] = {
            "columns": sql_execution.get("columns", []),
            "rows": _public_result_rows(sql_execution.get("rows")),
            "row_count": sql_execution.get("row_count", 0),
            "row_limit": sql_execution.get("row_limit"),
            "duration_ms": sql_execution.get("duration_ms"),
            "timeout_seconds": sql_execution.get("timeout_seconds"),
            "timeout_enforced": sql_execution.get("timeout_enforced"),
        }

    # Never surface the raw parse-exception text. The UI only needs the presence
    # of a parse failure (it renders a fixed public message), so redact the detail.
    if "parse_error" in public_metadata:
        public_metadata["parse_error"] = "parse_failed"

    return public_metadata


def _public_result_rows(value: object) -> list[dict[str, object]]:
    """Return UI-safe result preview rows from bounded execution metadata."""

    if not isinstance(value, list):
        return []

    rows: list[dict[str, object]] = []
    for row in value:
        if not isinstance(row, dict):
            continue
        rows.append({str(key): cell for key, cell in row.items() if _is_public_cell_value(cell)})
    return rows


def _is_public_cell_value(value: object) -> bool:
    """Return whether a cell value can be rendered directly in chat."""

    return value is None or isinstance(value, str | int | float | bool)


def get_message_generated_sql(message: ChatMessage) -> str | None:
    """Return the generated SQL carried by an assistant message, if any."""

    sql_generation = message.metadata_json.get("sql_generation")
    if not isinstance(sql_generation, dict):
        return None
    sql = sql_generation.get("sql")
    if isinstance(sql, str) and sql.strip():
        return sql
    return None


def _source_sql_hash_from_metadata(metadata: dict[str, object]) -> str:
    """Return the source message's stored SQL hash, or hash its SQL on the fly.

    The improvement telemetry service records the *original* SQL by its hash so
    the edited-SQL diff pair can be studied later without duplicating the SQL
    text; the message metadata already carries either ``sql_hash`` or the SQL
    itself, so we prefer the stored hash and fall back to a live hash of the
    generated SQL. Returns an empty string only when neither is available (the
    caller is already guarded against a missing generated SQL).
    """

    sql_generation = metadata.get("sql_generation")
    if isinstance(sql_generation, dict):
        stored_hash = sql_generation.get("sql_hash")
        if isinstance(stored_hash, str) and stored_hash:
            return stored_hash
        sql_text = sql_generation.get("sql")
        if isinstance(sql_text, str) and sql_text.strip():
            return hash_text(sql_text)
    return ""


def get_message_database_connection_id(message: ChatMessage) -> UUID | None:
    """Return the database connection id recorded on a chat message, if any."""

    raw_connection_id = message.metadata_json.get("database_connection_id")
    if not isinstance(raw_connection_id, str):
        return None
    try:
        return UUID(raw_connection_id)
    except ValueError:
        return None


def build_chat_sql_rerun_message_metadata(
    *,
    source_message: ChatMessage,
    database_connection_id: UUID,
    rerun_result: ChatSqlRerunResult,
) -> dict[str, object]:
    """Build assistant message metadata for a user-edited SQL rerun.

    Shaped like the pipeline's assistant metadata (``sql_generation``,
    ``sql_validation``, ``query_safety``, ``sql_execution``) so the existing
    chat result rendering works unchanged, plus ``sql_source: "user_edited"``
    to mark that the SQL came from a manual edit instead of the model.
    """

    execution = rerun_result.execution
    return {
        "database_connection_id": str(database_connection_id),
        "source_message_id": str(source_message.id),
        "sql_source": "user_edited",
        "query_pipeline_status": "answered",
        "sql_generation": {
            "sql": rerun_result.sql,
            "sql_hash": rerun_result.sql_hash,
            "confidence": None,
            "explanation": "User-edited SQL re-executed through the read-only gate.",
        },
        "sql_validation": {
            "is_valid": True,
            "errors": [],
        },
        "query_safety": serialize_query_safety_metadata(rerun_result.query_safety),
        "data_access_policy": serialize_data_access_policy_metadata(
            rerun_result.data_access_policy
        ),
        "sql_execution_status": "succeeded",
        "sql_execution": {
            "columns": execution.columns,
            "rows": execution.rows,
            "row_count": execution.row_count,
            "row_limit": execution.row_limit,
            "duration_ms": execution.duration_ms,
            "timeout_seconds": execution.timeout_seconds,
            "timeout_enforced": execution.timeout_enforced,
        },
    }


def build_chat_sql_rerun_audit_metadata(
    *,
    source_message: ChatMessage,
    assistant_message: ChatMessage,
    database_connection_id: UUID,
    rerun_result: ChatSqlRerunResult,
) -> dict[str, object]:
    """Build secretless audit metadata for a user-edited SQL rerun."""

    return {
        "source_message_id": str(source_message.id),
        "assistant_message_id": str(assistant_message.id),
        "database_connection_id": str(database_connection_id),
        "sql_source": "user_edited",
        "query_pipeline_status": "answered",
        "executed_sql_hash": rerun_result.sql_hash,
        "validation_status": True,
        "query_safety_status": rerun_result.query_safety.status,
        "data_access_policy_status": rerun_result.data_access_policy.status,
        "execution_status": "succeeded",
        "duration_ms": rerun_result.execution.duration_ms,
        "row_count": rerun_result.execution.row_count,
    }


@router.get(
    "/{workspace_id}/sessions/{chat_session_id}/messages",
    response_model=list[ChatMessageResponse],
)
def list_chat_messages_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[ChatMessageResponse]:
    """List messages inside a user-owned workspace chat session."""

    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    messages = list_chat_messages(session, current_user, workspace, chat_session)
    feedback_by_message_id = list_chat_message_feedback_by_message_id(
        session,
        current_user,
        workspace,
        chat_session,
        messages,
    )
    return [
        to_chat_message_response(message, feedback_by_message_id.get(message.id))
        for message in messages
    ]


@router.post(
    "/{workspace_id}/sessions/{chat_session_id}/messages",
    response_model=ChatMessageResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_chat_message_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    payload: ChatMessageCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ChatMessageResponse:
    """Create a user message inside a user-owned workspace chat session."""

    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    message = create_chat_message(
        session,
        current_user,
        workspace,
        chat_session,
        payload.content,
    )
    session.commit()
    session.refresh(message)
    return to_chat_message_response(message)


@router.delete(
    "/{workspace_id}/sessions/{chat_session_id}/messages",
    status_code=status.HTTP_204_NO_CONTENT,
)
def clear_chat_messages_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete all messages inside a user-owned workspace chat session."""

    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    deleted_message_count = delete_chat_messages(
        session,
        current_user,
        workspace,
        chat_session,
    )
    create_audit_log(
        session,
        event_type="chat_session.messages_cleared",
        user=current_user,
        workspace=workspace,
        metadata={
            "chat_session_id": str(chat_session.id),
            "deleted_message_count": deleted_message_count,
        },
    )
    session.commit()


@router.get(
    "/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback",
    response_model=ChatMessageFeedbackResponse,
)
def get_chat_message_feedback_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    message_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ChatMessageFeedbackResponse:
    """Return the current user's feedback for an assistant message."""

    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    message = get_feedback_target_message_or_404(
        session,
        current_user,
        workspace,
        chat_session,
        message_id,
    )
    feedback = get_chat_message_feedback(
        session,
        current_user,
        workspace,
        chat_session,
        message,
    )
    if feedback is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat message feedback was not found.",
        )
    return to_chat_message_feedback_response(feedback)


@router.put(
    "/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/feedback",
    response_model=ChatMessageFeedbackResponse,
)
def upsert_chat_message_feedback_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    message_id: UUID,
    payload: ChatMessageFeedbackUpsertRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> ChatMessageFeedbackResponse:
    """Create or update feedback for an assistant message."""

    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    message = get_feedback_target_message_or_404(
        session,
        current_user,
        workspace,
        chat_session,
        message_id,
    )
    feedback = upsert_chat_message_feedback(
        session,
        current_user,
        workspace,
        chat_session,
        message,
        rating=payload.rating,
        reason=payload.reason,
        metadata=payload.metadata,
    )
    create_audit_log(
        session,
        event_type="chat_message.feedback_recorded",
        user=current_user,
        workspace=workspace,
        metadata={
            "chat_session_id": str(chat_session.id),
            "chat_message_id": str(message.id),
            "rating": payload.rating.value,
            "reason_present": payload.reason is not None,
        },
    )
    session.commit()
    session.refresh(feedback)
    return to_chat_message_feedback_response(feedback)


@router.post(
    "/{workspace_id}/sessions/{chat_session_id}/ask",
    response_model=ChatQuestionResponse,
    status_code=status.HTTP_201_CREATED,
)
def ask_chat_question_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    payload: ChatQuestionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatQuestionResponse:
    """Persist a user question and non-executing SQL pipeline result."""

    enforce_chat_rate_limit(current_user.id, settings)
    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    try:
        require_text_within_limit(
            payload.question,
            field_name="question",
            max_chars=settings.chat_question_max_chars,
        )
    except AbuseGuardError as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(error),
        ) from error

    llm_connection = get_llm_provider_connection(
        session,
        workspace,
        payload.llm_provider_connection_id,
    )
    if llm_connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="LLM provider connection was not found.",
        )

    database_connection = get_accessible_database_connection(
        session,
        user=current_user,
        workspace=workspace,
        database_connection_id=payload.database_connection_id,
    )
    if database_connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    conversation_messages = list_chat_messages(
        session,
        current_user,
        workspace,
        chat_session,
    )
    request_metadata: dict[str, object] = {
        "llm_provider_connection_id": str(llm_connection.id),
        "database_connection_id": str(database_connection.id),
        "query_pipeline_status": "pending",
    }
    user_message = create_chat_message(
        session,
        current_user,
        workspace,
        chat_session,
        payload.question,
        metadata=request_metadata,
    )
    prior_clarification_question = _previous_clarification_question(conversation_messages)
    pipeline_started_at = perf_counter()
    pipeline_result = run_sql_pipeline_skeleton(
        question=payload.question,
        llm_connection=llm_connection,
        database_connection=database_connection,
        settings=settings,
        platform_session=session,
        user=current_user,
        chat_session=chat_session,
        conversation_messages=conversation_messages,
        response_language=workspace.response_language.value,
    )
    pipeline_latency_ms = max(round((perf_counter() - pipeline_started_at) * 1000), 0)
    assistant_message = create_chat_message(
        session,
        current_user,
        workspace,
        chat_session,
        pipeline_result.assistant_content,
        role=ChatMessageRole.ASSISTANT,
        metadata={
            **request_metadata,
            **build_public_chat_query_metadata(pipeline_result.metadata),
            "pipeline_latency_ms": pipeline_latency_ms,
        },
    )
    query_memory_candidate = maybe_create_query_memory_candidate(
        session,
        user=current_user,
        workspace=workspace,
        database_connection=database_connection,
        user_message=user_message,
        assistant_message=assistant_message,
        pipeline_metadata=pipeline_result.metadata,
    )
    create_audit_log(
        session,
        event_type="chat_query.completed",
        user=current_user,
        workspace=workspace,
        metadata=build_chat_query_audit_metadata(
            user_message=user_message,
            assistant_message=assistant_message,
            llm_provider_connection_id=llm_connection.id,
            database_connection_id=database_connection.id,
            pipeline_metadata=pipeline_result.metadata,
            query_memory_candidate_id=(
                query_memory_candidate.id if query_memory_candidate is not None else None
            ),
        ),
    )
    if prior_clarification_question is not None:
        record_clarification_outcome(
            session,
            workspace=workspace,
            user=current_user,
            asked_question_hash=hash_text(prior_clarification_question),
            answer_hash=hash_text(payload.question),
            resulting_status=_pipeline_status_label(pipeline_result.metadata),
        )
    session.commit()
    session.refresh(user_message)
    session.refresh(assistant_message)
    return ChatQuestionResponse(
        user_message=to_chat_message_response(user_message),
        assistant_message=to_chat_message_response(assistant_message),
    )


def _previous_clarification_question(
    conversation_messages: list[ChatMessage],
) -> str | None:
    """Return the prior assistant clarifying question when this turn answers one.

    Mirrors the pipeline's one-round guard: the most recent assistant turn is
    inspected, and its clarification question is returned only when that turn's
    metadata reports ``needs_clarification``. Any earlier clarifying question is
    ignored because the guard already forbids a second clarification per thread.
    """

    for message in reversed(conversation_messages):
        if message.role is not ChatMessageRole.ASSISTANT:
            continue
        if message.metadata_json.get("query_pipeline_status") != "needs_clarification":
            return None
        clarification = message.metadata_json.get("clarification")
        if isinstance(clarification, dict):
            question = clarification.get("question")
            if isinstance(question, str) and question.strip():
                return question
        return None
    return None


def _pipeline_status_label(pipeline_metadata: dict[str, object]) -> str:
    """Return the pipeline status label used for clarification outcome signals."""

    status_value = pipeline_metadata.get("query_pipeline_status")
    if isinstance(status_value, str) and status_value:
        return status_value
    return "unknown"


@router.post(
    "/{workspace_id}/sessions/{chat_session_id}/messages/{message_id}/rerun-sql",
    response_model=ChatSqlRerunResponse,
    status_code=status.HTTP_201_CREATED,
)
def rerun_chat_message_sql_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    message_id: UUID,
    payload: ChatSqlRerunRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatSqlRerunResponse:
    """Re-run user-edited SQL from an assistant message through the read-only gate."""

    enforce_chat_rate_limit(current_user.id, settings)
    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    # The rerun target rules are the feedback target rules: a user-owned
    # assistant message inside this workspace chat session.
    source_message = get_feedback_target_message_or_404(
        session,
        current_user,
        workspace,
        chat_session,
        message_id,
    )
    if get_message_generated_sql(source_message) is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The target message does not contain generated SQL.",
        )

    database_connection_id = get_message_database_connection_id(source_message)
    database_connection = (
        get_accessible_database_connection(
            session,
            user=current_user,
            workspace=workspace,
            database_connection_id=database_connection_id,
        )
        if database_connection_id is not None
        else None
    )
    if database_connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    source_sql_hash = _source_sql_hash_from_metadata(source_message.metadata_json)
    try:
        rerun_result = rerun_edited_sql(
            session,
            user=current_user,
            workspace=workspace,
            database_connection=database_connection,
            settings=settings,
            sql=payload.sql,
            row_limit=resolve_rerun_row_limit(source_message.metadata_json),
        )
    except ChatSqlRerunPolicyDeniedError as error:
        # Capture the improvement signal before returning the 400 so a workspace
        # that is measuring policy pressure sees rerun-time denials too.
        record_policy_denial(
            session,
            workspace=workspace,
            user=current_user,
            surface="chat_sql_rerun",
            rule_count=error.decision.rule_count,
            violation_count=len(error.decision.violations),
        )
        record_sql_edit_pair(
            session,
            workspace=workspace,
            user=current_user,
            source_message_id=str(source_message.id),
            source_sql_hash=source_sql_hash,
            edited_sql_hash=hash_text(payload.sql),
            edited_sql=payload.sql,
            validation_passed=True,
            execution_status="policy_denied",
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except ChatSqlRerunValidationError as error:
        record_sql_edit_pair(
            session,
            workspace=workspace,
            user=current_user,
            source_message_id=str(source_message.id),
            source_sql_hash=source_sql_hash,
            edited_sql_hash=hash_text(payload.sql),
            edited_sql=payload.sql,
            validation_passed=False,
            execution_status="not_started",
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except ChatSqlRerunExecutionError as error:
        record_sql_edit_pair(
            session,
            workspace=workspace,
            user=current_user,
            source_message_id=str(source_message.id),
            source_sql_hash=source_sql_hash,
            edited_sql_hash=hash_text(payload.sql),
            edited_sql=payload.sql,
            validation_passed=True,
            execution_status="failed",
        )
        session.commit()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    row_count = rerun_result.execution.row_count
    assistant_message = create_chat_message(
        session,
        current_user,
        workspace,
        chat_session,
        f"Ran the edited SQL and returned {row_count} row{'' if row_count == 1 else 's'}.",
        role=ChatMessageRole.ASSISTANT,
        metadata=build_public_chat_query_metadata(
            build_chat_sql_rerun_message_metadata(
                source_message=source_message,
                database_connection_id=database_connection.id,
                rerun_result=rerun_result,
            )
        ),
    )
    create_audit_log(
        session,
        event_type="chat_query.sql_rerun",
        user=current_user,
        workspace=workspace,
        metadata=build_chat_sql_rerun_audit_metadata(
            source_message=source_message,
            assistant_message=assistant_message,
            database_connection_id=database_connection.id,
            rerun_result=rerun_result,
        ),
    )
    record_sql_edit_pair(
        session,
        workspace=workspace,
        user=current_user,
        source_message_id=str(source_message.id),
        source_sql_hash=source_sql_hash,
        edited_sql_hash=rerun_result.sql_hash,
        edited_sql=rerun_result.sql,
        validation_passed=True,
        execution_status="succeeded",
    )
    session.commit()
    session.refresh(assistant_message)
    return ChatSqlRerunResponse(
        assistant_message=to_chat_message_response(assistant_message),
    )


def _ndjson_line(event: dict[str, object]) -> bytes:
    """Serialize a single newline-delimited JSON streaming event."""

    return (json.dumps(event, separators=(",", ":")) + "\n").encode("utf-8")


@router.post("/{workspace_id}/sessions/{chat_session_id}/ask/stream")
async def ask_chat_question_stream_endpoint(
    workspace_id: UUID,
    chat_session_id: UUID,
    payload: ChatQuestionRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> StreamingResponse:
    """Stream pipeline phase progress, then persist and return both messages.

    Phases are emitted as ``{"type": "phase", ...}`` events while the synchronous
    pipeline runs in a worker thread (with its own session); the final
    ``{"type": "done", ...}`` event carries the persisted user and assistant
    messages in the same shape as the non-streaming ``/ask`` endpoint.
    """

    enforce_chat_rate_limit(current_user.id, settings)
    workspace, chat_session = get_user_chat_session_or_404(
        session,
        current_user,
        workspace_id,
        chat_session_id,
    )
    try:
        require_text_within_limit(
            payload.question,
            field_name="question",
            max_chars=settings.chat_question_max_chars,
        )
    except AbuseGuardError as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(error),
        ) from error

    llm_connection = get_llm_provider_connection(
        session,
        workspace,
        payload.llm_provider_connection_id,
    )
    if llm_connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="LLM provider connection was not found.",
        )
    database_connection = get_accessible_database_connection(
        session,
        user=current_user,
        workspace=workspace,
        database_connection_id=payload.database_connection_id,
    )
    if database_connection is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Database connection was not found.",
        )

    question = payload.question
    workspace_id_value = workspace.id
    chat_session_id_value = chat_session.id
    user_id_value = current_user.id
    llm_connection_id_value = llm_connection.id
    database_connection_id_value = database_connection.id
    # Bind the worker session to the same engine as the request so the pipeline
    # thread persists to the same database (and honors test overrides).
    worker_engine = session.get_bind()
    # The pipeline runs on its own worker session, so release this request's
    # pooled connection now instead of holding it idle for the whole (slow)
    # stream — otherwise each streaming chat pins two platform connections.
    session.close()

    async def event_stream() -> AsyncIterator[bytes]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, object]] = asyncio.Queue()

        def on_phase(phase: str) -> None:
            loop.call_soon_threadsafe(queue.put_nowait, ("phase", phase))

        def run_and_persist() -> dict[str, object]:
            with Session(bind=worker_engine) as worker_session:
                workspace_obj = worker_session.get(Workspace, workspace_id_value)
                chat_session_obj = worker_session.get(ChatSession, chat_session_id_value)
                user_obj = worker_session.get(User, user_id_value)
                llm_obj = worker_session.get(LLMProviderConnection, llm_connection_id_value)
                database_obj = worker_session.get(
                    DatabaseConnection, database_connection_id_value
                )
                if (
                    workspace_obj is None
                    or chat_session_obj is None
                    or user_obj is None
                    or llm_obj is None
                    or database_obj is None
                ):
                    raise RuntimeError("Chat context is no longer available.")

                conversation_messages = list_chat_messages(
                    worker_session,
                    user_obj,
                    workspace_obj,
                    chat_session_obj,
                )
                prior_clarification_question = _previous_clarification_question(
                    conversation_messages
                )
                request_metadata: dict[str, object] = {
                    "llm_provider_connection_id": str(llm_obj.id),
                    "database_connection_id": str(database_obj.id),
                    "query_pipeline_status": "pending",
                }
                user_message = create_chat_message(
                    worker_session,
                    user_obj,
                    workspace_obj,
                    chat_session_obj,
                    question,
                    metadata=request_metadata,
                )
                pipeline_started_at = perf_counter()
                pipeline_result = run_sql_pipeline_skeleton(
                    question=question,
                    llm_connection=llm_obj,
                    database_connection=database_obj,
                    settings=settings,
                    platform_session=worker_session,
                    user=user_obj,
                    chat_session=chat_session_obj,
                    conversation_messages=conversation_messages,
                    response_language=workspace_obj.response_language.value,
                    on_phase=on_phase,
                )
                pipeline_latency_ms = max(
                    round((perf_counter() - pipeline_started_at) * 1000), 0
                )
                assistant_message = create_chat_message(
                    worker_session,
                    user_obj,
                    workspace_obj,
                    chat_session_obj,
                    pipeline_result.assistant_content,
                    role=ChatMessageRole.ASSISTANT,
                    metadata={
                        **request_metadata,
                        **build_public_chat_query_metadata(pipeline_result.metadata),
                        "pipeline_latency_ms": pipeline_latency_ms,
                    },
                )
                query_memory_candidate = maybe_create_query_memory_candidate(
                    worker_session,
                    user=user_obj,
                    workspace=workspace_obj,
                    database_connection=database_obj,
                    user_message=user_message,
                    assistant_message=assistant_message,
                    pipeline_metadata=pipeline_result.metadata,
                )
                create_audit_log(
                    worker_session,
                    event_type="chat_query.completed",
                    user=user_obj,
                    workspace=workspace_obj,
                    metadata=build_chat_query_audit_metadata(
                        user_message=user_message,
                        assistant_message=assistant_message,
                        llm_provider_connection_id=llm_obj.id,
                        database_connection_id=database_obj.id,
                        pipeline_metadata=pipeline_result.metadata,
                        query_memory_candidate_id=(
                            query_memory_candidate.id
                            if query_memory_candidate is not None
                            else None
                        ),
                    ),
                )
                if prior_clarification_question is not None:
                    record_clarification_outcome(
                        worker_session,
                        workspace=workspace_obj,
                        user=user_obj,
                        asked_question_hash=hash_text(prior_clarification_question),
                        answer_hash=hash_text(question),
                        resulting_status=_pipeline_status_label(pipeline_result.metadata),
                    )
                worker_session.commit()
                worker_session.refresh(user_message)
                worker_session.refresh(assistant_message)
                return {
                    "user_message": to_chat_message_response(user_message).model_dump(
                        mode="json"
                    ),
                    "assistant_message": to_chat_message_response(
                        assistant_message
                    ).model_dump(mode="json"),
                }

        async def runner() -> None:
            try:
                result = await asyncio.to_thread(run_and_persist)
                loop.call_soon_threadsafe(queue.put_nowait, ("done", result))
            except Exception as error:  # noqa: BLE001
                loop.call_soon_threadsafe(queue.put_nowait, ("error", error))

        task = asyncio.create_task(runner())
        try:
            while True:
                kind, value = await queue.get()
                if kind == "phase":
                    yield _ndjson_line({"type": "phase", "phase": cast(str, value)})
                elif kind == "done":
                    yield _ndjson_line({"type": "done", **cast("dict[str, object]", value)})
                    return
                else:
                    yield _ndjson_line(
                        {
                            "type": "error",
                            "message": "The assistant could not complete the request.",
                        }
                    )
                    return
        finally:
            await task

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")
