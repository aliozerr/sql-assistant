from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from sql_assistant.auth.dependencies import require_platform_admin, require_platform_console
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.admin.audit_explorer_service import (
    PlatformAuditEventRow,
    list_platform_audit_events,
)
from sql_assistant.platform.admin.membership_service import (
    LastOwnerRemovalError,
    MembershipNotFoundError,
    remove_workspace_membership,
)
from sql_assistant.platform.admin.overview_service import (
    PlatformOverview,
    get_platform_overview,
)
from sql_assistant.platform.admin.role_service import (
    PlatformRoleError,
    grant_platform_auditor,
    revoke_platform_auditor,
)
from sql_assistant.platform.admin.schemas import (
    PlatformAuditEventListResponse,
    PlatformAuditEventResponse,
    PlatformDailyUsageResponse,
    PlatformMembershipRemovedResponse,
    PlatformOperationCountResponse,
    PlatformOverviewResponse,
    PlatformOverviewTotalsResponse,
    PlatformSignalCountResponse,
    PlatformUserDetailResponse,
    PlatformUserListResponse,
    PlatformUserMembershipResponse,
    PlatformUserSummaryResponse,
    PlatformUserUsageTotalsResponse,
)
from sql_assistant.platform.admin.user_service import (
    PlatformUserDetail,
    PlatformUserRow,
    get_platform_user_detail,
    get_platform_user_row,
    list_platform_users,
    set_user_active,
)
from sql_assistant.platform.models import User, Workspace
from sql_assistant.platform.observability.audit_service import create_audit_log

router = APIRouter(prefix="/platform", tags=["platform-admin"])


def _to_overview_response(overview: PlatformOverview) -> PlatformOverviewResponse:
    return PlatformOverviewResponse(
        totals=PlatformOverviewTotalsResponse(
            user_count=overview.totals.user_count,
            active_user_count=overview.totals.active_user_count,
            workspace_count=overview.totals.workspace_count,
            database_connection_count=overview.totals.database_connection_count,
            llm_connection_count=overview.totals.llm_connection_count,
        ),
        usage_window_days=overview.usage_window_days,
        daily_usage=[
            PlatformDailyUsageResponse(
                date=day.date,
                call_count=day.call_count,
                input_tokens=day.input_tokens,
                output_tokens=day.output_tokens,
                error_count=day.error_count,
            )
            for day in overview.daily_usage
        ],
        operation_window_days=overview.operation_window_days,
        operation_breakdown=[
            PlatformOperationCountResponse(
                operation_type=item.operation_type,
                count=item.count,
            )
            for item in overview.operation_breakdown
        ],
        signal_window_days=overview.signal_window_days,
        signal_breakdown=[
            PlatformSignalCountResponse(
                signal_type=item.signal_type,
                count=item.count,
            )
            for item in overview.signal_breakdown
        ],
    )


def _to_user_summary(row: PlatformUserRow) -> PlatformUserSummaryResponse:
    return PlatformUserSummaryResponse(
        id=row.id,
        email=row.email,
        platform_role=row.platform_role,
        is_active=row.is_active,
        created_at=row.created_at,
        last_activity_at=row.last_activity_at,
        workspace_count=row.workspace_count,
    )


def _to_user_detail(detail: PlatformUserDetail) -> PlatformUserDetailResponse:
    return PlatformUserDetailResponse(
        id=detail.id,
        email=detail.email,
        full_name=detail.full_name,
        platform_role=detail.platform_role,
        is_active=detail.is_active,
        created_at=detail.created_at,
        last_activity_at=detail.last_activity_at,
        memberships=[
            PlatformUserMembershipResponse(
                workspace_id=membership.workspace_id,
                workspace_name=membership.workspace_name,
                role=membership.role,
            )
            for membership in detail.memberships
        ],
        workspace_count=detail.workspace_count,
        chat_session_count=detail.chat_session_count,
        database_connections_used=detail.database_connections_used,
        usage=PlatformUserUsageTotalsResponse(
            window_days=detail.usage.window_days,
            call_count=detail.usage.call_count,
            input_tokens=detail.usage.input_tokens,
            output_tokens=detail.usage.output_tokens,
            error_count=detail.usage.error_count,
        ),
    )


def _to_audit_event(row: PlatformAuditEventRow) -> PlatformAuditEventResponse:
    return PlatformAuditEventResponse(
        id=row.id,
        event_type=row.event_type,
        user_id=row.user_id,
        workspace_id=row.workspace_id,
        created_at=row.created_at,
        metadata_summary=row.metadata_summary,
    )


def _load_target_user(session: Session, user_id: UUID) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User was not found.",
        )
    return user


@router.get("/overview", response_model=PlatformOverviewResponse)
def get_platform_overview_endpoint(
    _admin: Annotated[User, Depends(require_platform_console)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PlatformOverviewResponse:
    """Return cross-tenant counts plus recent usage aggregates (metadata only)."""

    return _to_overview_response(get_platform_overview(session))


@router.get("/users", response_model=PlatformUserListResponse)
def list_platform_users_endpoint(
    _admin: Annotated[User, Depends(require_platform_console)],
    session: Annotated[Session, Depends(get_db_session)],
    email: Annotated[str | None, Query(max_length=320)] = None,
    is_active: Annotated[bool | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlatformUserListResponse:
    """Return a filtered, paginated user list (id/email/role/status/activity)."""

    page = list_platform_users(
        session,
        email_filter=email,
        is_active=is_active,
        limit=limit,
        offset=offset,
    )
    return PlatformUserListResponse(
        users=[_to_user_summary(row) for row in page.users],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/users/{user_id}", response_model=PlatformUserDetailResponse)
def get_platform_user_endpoint(
    user_id: UUID,
    _admin: Annotated[User, Depends(require_platform_console)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PlatformUserDetailResponse:
    """Return one user's memberships and secretless counts (no content)."""

    detail = get_platform_user_detail(session, user_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User was not found.",
        )
    return _to_user_detail(detail)


@router.get("/audit-events", response_model=PlatformAuditEventListResponse)
def list_platform_audit_events_endpoint(
    _admin: Annotated[User, Depends(require_platform_console)],
    session: Annotated[Session, Depends(get_db_session)],
    user_id: Annotated[UUID | None, Query()] = None,
    workspace_id: Annotated[UUID | None, Query()] = None,
    event_type_prefix: Annotated[str | None, Query(max_length=120)] = None,
    start: Annotated[datetime | None, Query()] = None,
    end: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlatformAuditEventListResponse:
    """Return a filtered, paginated platform-wide audit explorer page."""

    page = list_platform_audit_events(
        session,
        user_id=user_id,
        workspace_id=workspace_id,
        event_type_prefix=event_type_prefix,
        start=start,
        end=end,
        limit=limit,
        offset=offset,
    )
    return PlatformAuditEventListResponse(
        events=[_to_audit_event(row) for row in page.events],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("/users/{user_id}/deactivate", response_model=PlatformUserSummaryResponse)
def deactivate_platform_user_endpoint(
    user_id: UUID,
    admin: Annotated[User, Depends(require_platform_admin)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PlatformUserSummaryResponse:
    """Suspend a user account; the acting admin cannot deactivate themselves."""

    target = _load_target_user(session, user_id)
    if target.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A platform administrator cannot deactivate their own account.",
        )
    set_user_active(session, user=target, is_active=False)
    create_audit_log(
        session,
        event_type="platform_admin.user_deactivated",
        user=admin,
        metadata={"actor_user_id": str(admin.id), "target_user_id": str(target.id)},
    )
    summary = _to_user_summary(get_platform_user_row(session, target))
    session.commit()
    return summary


@router.post("/users/{user_id}/reactivate", response_model=PlatformUserSummaryResponse)
def reactivate_platform_user_endpoint(
    user_id: UUID,
    admin: Annotated[User, Depends(require_platform_admin)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PlatformUserSummaryResponse:
    """Restore a suspended user account."""

    target = _load_target_user(session, user_id)
    set_user_active(session, user=target, is_active=True)
    create_audit_log(
        session,
        event_type="platform_admin.user_reactivated",
        user=admin,
        metadata={"actor_user_id": str(admin.id), "target_user_id": str(target.id)},
    )
    summary = _to_user_summary(get_platform_user_row(session, target))
    session.commit()
    return summary


@router.post("/users/{user_id}/auditor-role", response_model=PlatformUserSummaryResponse)
def grant_platform_auditor_endpoint(
    user_id: UUID,
    admin: Annotated[User, Depends(require_platform_admin)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PlatformUserSummaryResponse:
    """Grant the read-only platform auditor role to a user (admin only)."""

    target = _load_target_user(session, user_id)
    previous_role = target.platform_role
    try:
        grant_platform_auditor(session, user=target)
    except PlatformRoleError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    create_audit_log(
        session,
        event_type="platform_admin.auditor_role_granted",
        user=admin,
        metadata={
            "actor_user_id": str(admin.id),
            "target_user_id": str(target.id),
            "previous_role": previous_role.value,
            "new_role": target.platform_role.value,
        },
    )
    summary = _to_user_summary(get_platform_user_row(session, target))
    session.commit()
    return summary


@router.delete("/users/{user_id}/auditor-role", response_model=PlatformUserSummaryResponse)
def revoke_platform_auditor_endpoint(
    user_id: UUID,
    admin: Annotated[User, Depends(require_platform_admin)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PlatformUserSummaryResponse:
    """Revoke the platform auditor role, returning the user to an ordinary user."""

    target = _load_target_user(session, user_id)
    previous_role = target.platform_role
    try:
        revoke_platform_auditor(session, user=target)
    except PlatformRoleError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    create_audit_log(
        session,
        event_type="platform_admin.auditor_role_revoked",
        user=admin,
        metadata={
            "actor_user_id": str(admin.id),
            "target_user_id": str(target.id),
            "previous_role": previous_role.value,
            "new_role": target.platform_role.value,
        },
    )
    summary = _to_user_summary(get_platform_user_row(session, target))
    session.commit()
    return summary


@router.delete(
    "/workspaces/{workspace_id}/members/{user_id}",
    response_model=PlatformMembershipRemovedResponse,
)
def remove_workspace_member_endpoint(
    workspace_id: UUID,
    user_id: UUID,
    admin: Annotated[User, Depends(require_platform_admin)],
    session: Annotated[Session, Depends(get_db_session)],
) -> PlatformMembershipRemovedResponse:
    """Remove a workspace membership; refuses to remove a workspace's last owner."""

    try:
        removed = remove_workspace_membership(
            session,
            workspace_id=workspace_id,
            user_id=user_id,
        )
    except MembershipNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        ) from error
    except LastOwnerRemovalError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error
    create_audit_log(
        session,
        event_type="platform_admin.workspace_member_removed",
        user=admin,
        workspace=session.get(Workspace, removed.workspace_id),
        metadata={
            "actor_user_id": str(admin.id),
            "target_user_id": str(removed.user_id),
            "workspace_id": str(removed.workspace_id),
            "membership_id": str(removed.membership_id),
            "membership_role": removed.role.value,
        },
    )
    response = PlatformMembershipRemovedResponse(
        workspace_id=removed.workspace_id,
        user_id=removed.user_id,
        role=removed.role,
        removed=True,
    )
    session.commit()
    return response
