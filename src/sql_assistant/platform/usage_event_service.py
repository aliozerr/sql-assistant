from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    ChatSession,
    DatabaseConnection,
    LLMProviderConnection,
    UsageEvent,
    UsageEventStatus,
    UsageOperationType,
    User,
    Workspace,
)


def create_usage_event(
    session: Session,
    *,
    workspace: Workspace,
    operation_type: UsageOperationType,
    status: UsageEventStatus,
    user: User | None = None,
    chat_session: ChatSession | None = None,
    llm_provider_connection: LLMProviderConnection | None = None,
    database_connection: DatabaseConnection | None = None,
    model: str | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    total_tokens: int | None = None,
    estimated_cost_usd: float | None = None,
    duration_ms: int | None = None,
    error_code: str | None = None,
    metadata: dict[str, object] | None = None,
) -> UsageEvent:
    """Create a secretless usage event in the current transaction."""

    usage_event = UsageEvent(
        workspace=workspace,
        user=user,
        chat_session=chat_session,
        llm_provider_connection=llm_provider_connection,
        database_connection=database_connection,
        model=model,
        operation_type=operation_type,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        estimated_cost_usd=estimated_cost_usd,
        duration_ms=duration_ms,
        status=status,
        error_code=error_code,
        metadata_json=metadata or {},
    )
    session.add(usage_event)
    return usage_event


def list_usage_events_for_workspace(
    session: Session,
    workspace: Workspace,
) -> list[UsageEvent]:
    """Return usage events for a workspace from newest to oldest."""

    statement = (
        select(UsageEvent)
        .where(UsageEvent.workspace_id == workspace.id)
        .order_by(UsageEvent.created_at.desc(), UsageEvent.id.desc())
    )
    return list(session.scalars(statement).all())
