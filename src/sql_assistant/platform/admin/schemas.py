from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from sql_assistant.platform.models import PlatformRole, WorkspaceRole


class PlatformOverviewTotalsResponse(BaseModel):
    """Cross-tenant entity counts shown on the platform overview."""

    user_count: int
    active_user_count: int
    workspace_count: int
    database_connection_count: int
    llm_connection_count: int


class PlatformDailyUsageResponse(BaseModel):
    """One calendar day of platform-wide usage aggregates."""

    date: date
    call_count: int
    input_tokens: int
    output_tokens: int
    error_count: int


class PlatformOperationCountResponse(BaseModel):
    """Usage-event count for one operation type in the recent window."""

    operation_type: str
    count: int


class PlatformSignalCountResponse(BaseModel):
    """Count of one product-improvement signal type in the recent window."""

    signal_type: str
    count: int


class PlatformOverviewResponse(BaseModel):
    """Secretless platform overview returned to the console."""

    totals: PlatformOverviewTotalsResponse
    usage_window_days: int
    daily_usage: list[PlatformDailyUsageResponse]
    operation_window_days: int
    operation_breakdown: list[PlatformOperationCountResponse]
    signal_window_days: int
    signal_breakdown: list[PlatformSignalCountResponse]


class PlatformUserSummaryResponse(BaseModel):
    """One user row in the platform user list (metadata only)."""

    id: UUID
    email: str
    platform_role: PlatformRole
    is_active: bool
    created_at: datetime
    last_activity_at: datetime | None
    workspace_count: int


class PlatformUserListResponse(BaseModel):
    """A paginated slice of the platform user list."""

    users: list[PlatformUserSummaryResponse]
    total: int
    limit: int
    offset: int


class PlatformUserMembershipResponse(BaseModel):
    """One workspace a user belongs to, with their role in it."""

    workspace_id: UUID
    workspace_name: str
    role: WorkspaceRole


class PlatformUserUsageTotalsResponse(BaseModel):
    """A user's usage aggregates over the recent window (metadata only)."""

    window_days: int
    call_count: int
    input_tokens: int
    output_tokens: int
    error_count: int


class PlatformUserDetailResponse(BaseModel):
    """Full platform detail for one user: memberships plus secretless counts."""

    id: UUID
    email: str
    full_name: str | None
    platform_role: PlatformRole
    is_active: bool
    created_at: datetime
    last_activity_at: datetime | None
    memberships: list[PlatformUserMembershipResponse]
    workspace_count: int
    chat_session_count: int
    database_connections_used: int
    usage: PlatformUserUsageTotalsResponse


class PlatformAuditEventResponse(BaseModel):
    """One platform-wide audit event with a whitelisted metadata summary.

    ``metadata_summary`` is populated exclusively by the audit explorer's
    whitelist projection (ids/statuses/hashes/counts only), never from the raw
    ``metadata_json``.
    """

    id: UUID
    event_type: str
    user_id: UUID | None
    workspace_id: UUID | None
    created_at: datetime
    metadata_summary: dict[str, object]


class PlatformAuditEventListResponse(BaseModel):
    """A paginated slice of the platform-wide audit explorer."""

    events: list[PlatformAuditEventResponse]
    total: int
    limit: int
    offset: int


class PlatformMembershipRemovedResponse(BaseModel):
    """Result of removing a workspace membership from the console."""

    workspace_id: UUID
    user_id: UUID
    role: WorkspaceRole
    removed: bool
