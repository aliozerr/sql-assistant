from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import AuditLog

MAX_PAGE_LIMIT = 200

# The maximum length of a whitelisted string value. Every allowed key below
# carries an id, hash, status, or short enum, so this cap is generous while
# still refusing anything long enough to be free text.
_MAX_SAFE_VALUE_CHARS = 128

# Explicit allowlist of audit metadata keys the platform console may surface.
# Only ids, statuses, enums, hashes, counts, and flags appear here — never
# free-text fields (question, answer, sql, names, reasons). The projection
# below emits ONLY these keys, so an audit event that ever gained a sensitive
# field would not leak it unless the key were consciously added here.
_SAFE_AUDIT_METADATA_KEYS: frozenset[str] = frozenset(
    {
        # entity ids
        "actor_user_id",
        "target_user_id",
        "workspace_id",
        "membership_id",
        "chat_session_id",
        "chat_message_id",
        "user_message_id",
        "assistant_message_id",
        "database_connection_id",
        "llm_provider_connection_id",
        "query_memory_candidate_id",
        "dashboard_id",
        "saved_report_id",
        "report_schedule_id",
        "rule_id",
        "grantee_user_id",
        # roles / role transitions
        "role",
        "previous_role",
        "new_role",
        "membership_role",
        # statuses / enums
        "status",
        "rating",
        "rule_type",
        "query_pipeline_status",
        "data_access_policy_status",
        "validation_status",
        "execution_status",
        "llm_judge_status",
        "llm_judge_recommended_action",
        "visualization_status",
        "visualization_chart_type",
        "visualization_fallback_reason",
        # hashes
        "generated_sql_hash",
        "sql_hash",
        "schema_hash",
        # counts / numeric aggregates
        "row_count",
        "duration_ms",
        "pipeline_latency_ms",
        "deleted_message_count",
        "deleted_event_count",
        "recipients_notified",
        "attempt_count",
        "llm_judge_score",
        "visualization_confidence",
        # flags
        "email_sent",
        "reason_present",
        "is_active",
        "is_valid",
        "email_verified",
    }
)


@dataclass(frozen=True)
class PlatformAuditEventRow:
    """One platform-wide audit event row with a whitelisted metadata summary."""

    id: UUID
    event_type: str
    user_id: UUID | None
    workspace_id: UUID | None
    created_at: datetime
    metadata_summary: dict[str, object]


@dataclass(frozen=True)
class PlatformAuditEventPage:
    """A paginated slice of the platform-wide audit explorer."""

    events: list[PlatformAuditEventRow]
    total: int
    limit: int
    offset: int


def project_safe_audit_metadata(metadata: Mapping[str, object]) -> dict[str, object]:
    """Project an audit event's metadata down to a whitelisted, scalar-only summary.

    Never returns the raw ``metadata_json``: it copies only allowlisted keys and
    only when the value is a scalar (bool/int/float/None, or a short string).
    Nested objects/arrays and any non-allowlisted key are dropped, so leaking a
    free-text field through the console is structurally impossible.
    """

    summary: dict[str, object] = {}
    for key in _SAFE_AUDIT_METADATA_KEYS:
        if key not in metadata:
            continue
        value = metadata[key]
        if value is None or isinstance(value, bool | int | float):
            summary[key] = value
        elif isinstance(value, str) and len(value) <= _MAX_SAFE_VALUE_CHARS:
            summary[key] = value
    return summary


def list_platform_audit_events(
    session: Session,
    *,
    user_id: UUID | None = None,
    workspace_id: UUID | None = None,
    event_type_prefix: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PlatformAuditEventPage:
    """Return a filtered, paginated slice of the platform-wide audit log."""

    resolved_limit = max(1, min(limit, MAX_PAGE_LIMIT))
    resolved_offset = max(0, offset)

    conditions = []
    if user_id is not None:
        conditions.append(AuditLog.user_id == user_id)
    if workspace_id is not None:
        conditions.append(AuditLog.workspace_id == workspace_id)
    if event_type_prefix:
        needle = event_type_prefix.strip()
        if needle:
            conditions.append(AuditLog.event_type.startswith(needle))
    if start is not None:
        conditions.append(AuditLog.created_at >= start)
    if end is not None:
        conditions.append(AuditLog.created_at <= end)

    total = int(session.scalar(select(func.count(AuditLog.id)).where(*conditions)) or 0)

    statement = (
        select(AuditLog)
        .where(*conditions)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(resolved_limit)
        .offset(resolved_offset)
    )
    events = [
        PlatformAuditEventRow(
            id=audit_log.id,
            event_type=audit_log.event_type,
            user_id=audit_log.user_id,
            workspace_id=audit_log.workspace_id,
            created_at=audit_log.created_at,
            metadata_summary=project_safe_audit_metadata(audit_log.metadata_json),
        )
        for audit_log in session.scalars(statement).all()
    ]
    return PlatformAuditEventPage(
        events=events,
        total=total,
        limit=resolved_limit,
        offset=resolved_offset,
    )
