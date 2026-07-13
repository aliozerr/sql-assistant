from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    AuditLog,
    ChatSession,
    PlatformRole,
    UsageEvent,
    UsageEventStatus,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)

DEFAULT_USAGE_WINDOW_DAYS = 30
MAX_PAGE_LIMIT = 200


@dataclass(frozen=True)
class PlatformUserRow:
    """One user row in the platform user list (metadata only)."""

    id: UUID
    email: str
    platform_role: PlatformRole
    is_active: bool
    created_at: datetime
    last_activity_at: datetime | None
    workspace_count: int


@dataclass(frozen=True)
class PlatformUserPage:
    """A paginated slice of the platform user list."""

    users: list[PlatformUserRow]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class PlatformUserMembership:
    """One workspace a user belongs to, with their role in it."""

    workspace_id: UUID
    workspace_name: str
    role: WorkspaceRole


@dataclass(frozen=True)
class PlatformUserUsageTotals:
    """A user's usage aggregates over the recent window (metadata only)."""

    window_days: int
    call_count: int
    input_tokens: int
    output_tokens: int
    error_count: int


@dataclass(frozen=True)
class PlatformUserDetail:
    """Full platform detail for one user: memberships plus secretless counts."""

    id: UUID
    email: str
    full_name: str | None
    platform_role: PlatformRole
    is_active: bool
    created_at: datetime
    last_activity_at: datetime | None
    memberships: list[PlatformUserMembership]
    workspace_count: int
    chat_session_count: int
    database_connections_used: int
    usage: PlatformUserUsageTotals


def list_platform_users(
    session: Session,
    *,
    email_filter: str | None = None,
    is_active: bool | None = None,
    limit: int = 50,
    offset: int = 0,
) -> PlatformUserPage:
    """Return a filtered, paginated slice of the platform user list."""

    resolved_limit = max(1, min(limit, MAX_PAGE_LIMIT))
    resolved_offset = max(0, offset)

    conditions = []
    if email_filter:
        needle = email_filter.strip().lower()
        if needle:
            conditions.append(func.lower(User.email).contains(needle))
    if is_active is not None:
        conditions.append(User.is_active.is_(is_active))

    total = int(session.scalar(select(func.count(User.id)).where(*conditions)) or 0)

    workspace_count_subquery = (
        select(func.count(WorkspaceMember.id))
        .where(WorkspaceMember.user_id == User.id)
        .correlate(User)
        .scalar_subquery()
    )
    usage_last_subquery = (
        select(func.max(UsageEvent.created_at))
        .where(UsageEvent.user_id == User.id)
        .correlate(User)
        .scalar_subquery()
    )
    audit_last_subquery = (
        select(func.max(AuditLog.created_at))
        .where(AuditLog.user_id == User.id)
        .correlate(User)
        .scalar_subquery()
    )

    statement = (
        select(
            User.id,
            User.email,
            User.platform_role,
            User.is_active,
            User.created_at,
            workspace_count_subquery,
            usage_last_subquery,
            audit_last_subquery,
        )
        .where(*conditions)
        .order_by(User.created_at.desc(), User.id.desc())
        .limit(resolved_limit)
        .offset(resolved_offset)
    )

    users = [
        PlatformUserRow(
            id=user_id,
            email=email,
            platform_role=PlatformRole(platform_role),
            is_active=bool(is_active_value),
            created_at=created_at,
            last_activity_at=_max_datetime(usage_last, audit_last),
            workspace_count=int(workspace_count or 0),
        )
        for (
            user_id,
            email,
            platform_role,
            is_active_value,
            created_at,
            workspace_count,
            usage_last,
            audit_last,
        ) in session.execute(statement).all()
    ]
    return PlatformUserPage(
        users=users,
        total=total,
        limit=resolved_limit,
        offset=resolved_offset,
    )


def get_platform_user_detail(
    session: Session,
    user_id: UUID,
    *,
    now: datetime | None = None,
    usage_window_days: int = DEFAULT_USAGE_WINDOW_DAYS,
) -> PlatformUserDetail | None:
    """Return platform detail for one user, or ``None`` when they do not exist."""

    user = session.get(User, user_id)
    if user is None:
        return None
    resolved_now = now or datetime.now(UTC)

    memberships = _user_memberships(session, user_id)
    chat_session_count = int(
        session.scalar(
            select(func.count(ChatSession.id)).where(ChatSession.user_id == user_id)
        )
        or 0
    )
    database_connections_used = int(
        session.scalar(
            select(func.count(func.distinct(UsageEvent.database_connection_id))).where(
                UsageEvent.user_id == user_id,
                UsageEvent.database_connection_id.is_not(None),
            )
        )
        or 0
    )
    usage = _user_usage_totals(
        session,
        user_id,
        now=resolved_now,
        window_days=usage_window_days,
    )
    last_activity_at = _user_last_activity(session, user_id)

    return PlatformUserDetail(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        platform_role=user.platform_role,
        is_active=user.is_active,
        created_at=user.created_at,
        last_activity_at=last_activity_at,
        memberships=memberships,
        workspace_count=len(memberships),
        chat_session_count=chat_session_count,
        database_connections_used=database_connections_used,
        usage=usage,
    )


def set_user_active(session: Session, *, user: User, is_active: bool) -> User:
    """Flip a user's ``is_active`` flag and flush the change into the transaction."""

    user.is_active = is_active
    session.add(user)
    session.flush()
    return user


def get_platform_user_row(session: Session, user: User) -> PlatformUserRow:
    """Return the list-row summary for a single user (used by mutation responses)."""

    workspace_count = int(
        session.scalar(
            select(func.count(WorkspaceMember.id)).where(WorkspaceMember.user_id == user.id)
        )
        or 0
    )
    return PlatformUserRow(
        id=user.id,
        email=user.email,
        platform_role=user.platform_role,
        is_active=user.is_active,
        created_at=user.created_at,
        last_activity_at=_user_last_activity(session, user.id),
        workspace_count=workspace_count,
    )


def _user_memberships(session: Session, user_id: UUID) -> list[PlatformUserMembership]:
    statement = (
        select(Workspace.id, Workspace.name, WorkspaceMember.role)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == user_id)
        .order_by(Workspace.name.asc(), Workspace.id.asc())
    )
    return [
        PlatformUserMembership(
            workspace_id=workspace_id,
            workspace_name=workspace_name,
            role=WorkspaceRole(role),
        )
        for workspace_id, workspace_name, role in session.execute(statement).all()
    ]


def _user_usage_totals(
    session: Session,
    user_id: UUID,
    *,
    now: datetime,
    window_days: int,
) -> PlatformUserUsageTotals:
    span = max(1, window_days)
    cutoff = now - timedelta(days=span)
    statement = select(
        func.count(UsageEvent.id),
        func.coalesce(func.sum(UsageEvent.input_tokens), 0),
        func.coalesce(func.sum(UsageEvent.output_tokens), 0),
        func.coalesce(
            func.sum(case((UsageEvent.status == UsageEventStatus.FAILED, 1), else_=0)),
            0,
        ),
    ).where(
        UsageEvent.user_id == user_id,
        UsageEvent.created_at >= cutoff,
    )
    call_count, input_tokens, output_tokens, error_count = session.execute(statement).one()
    return PlatformUserUsageTotals(
        window_days=span,
        call_count=int(call_count or 0),
        input_tokens=int(input_tokens or 0),
        output_tokens=int(output_tokens or 0),
        error_count=int(error_count or 0),
    )


def _user_last_activity(session: Session, user_id: UUID) -> datetime | None:
    usage_last = session.scalar(
        select(func.max(UsageEvent.created_at)).where(UsageEvent.user_id == user_id)
    )
    audit_last = session.scalar(
        select(func.max(AuditLog.created_at)).where(AuditLog.user_id == user_id)
    )
    return _max_datetime(usage_last, audit_last)


def _max_datetime(first: datetime | None, second: datetime | None) -> datetime | None:
    candidates = [value for value in (first, second) if isinstance(value, datetime)]
    if not candidates:
        return None
    return max(candidates)
