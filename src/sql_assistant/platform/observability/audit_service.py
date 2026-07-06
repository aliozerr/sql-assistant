from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import AuditLog, User, Workspace
from sql_assistant.platform.observability.metadata_sanitizer import sanitize_metadata


def create_audit_log(
    session: Session,
    event_type: str,
    user: User | None = None,
    workspace: Workspace | None = None,
    metadata: dict[str, object] | None = None,
) -> AuditLog:
    """Create an audit log record in the current transaction."""

    audit_log = AuditLog(
        user=user,
        workspace=workspace,
        event_type=event_type,
        metadata_json=sanitize_metadata(metadata),
    )
    session.add(audit_log)
    session.flush()
    return audit_log


def list_audit_logs_for_user(session: Session, user: User) -> list[AuditLog]:
    """Return audit logs associated with a user."""

    statement = (
        select(AuditLog)
        .where(AuditLog.user_id == user.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    return list(session.scalars(statement).all())


def list_audit_logs_for_workspace(session: Session, workspace: Workspace) -> list[AuditLog]:
    """Return audit logs associated with a workspace."""

    statement = (
        select(AuditLog)
        .where(AuditLog.workspace_id == workspace.id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    return list(session.scalars(statement).all())


def list_account_audit_logs_for_user(session: Session, user: User) -> list[AuditLog]:
    """Return a user's account-level audit logs (auth events not tied to a workspace)."""

    statement = (
        select(AuditLog)
        .where(AuditLog.user_id == user.id, AuditLog.workspace_id.is_(None))
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
    )
    return list(session.scalars(statement).all())


def prune_old_audit_logs(
    session: Session,
    retention_days: int,
    *,
    now: datetime | None = None,
) -> int:
    """Delete audit logs older than the configured retention window."""

    if retention_days <= 0:
        return 0
    resolved_now = now or datetime.now(UTC)
    cutoff = resolved_now - timedelta(days=retention_days)
    # Set-based delete: never load the (potentially huge) expired backlog into
    # Python. rowcount reports exactly how many rows were removed.
    result = cast(
        CursorResult[Any],
        session.execute(delete(AuditLog).where(AuditLog.created_at < cutoff)),
    )
    session.flush()
    return int(result.rowcount or 0)
