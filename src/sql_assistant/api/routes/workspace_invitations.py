from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.auth.email_delivery import (
    EmailDeliveryConfigurationError,
    EmailDeliveryError,
    send_workspace_invitation_email,
)
from sql_assistant.core.config import Settings, get_settings
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import User, WorkspaceInvitation, WorkspaceRole
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.schemas import (
    WorkspaceInvitationAcceptResponse,
    WorkspaceInvitationCreateRequest,
    WorkspaceInvitationPublicResponse,
    WorkspaceInvitationResponse,
    WorkspaceResponse,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)
from sql_assistant.platform.workspace.workspace_invitation_service import (
    DuplicateWorkspaceInvitationError,
    WorkspaceInvitationEmailMismatchError,
    WorkspaceInvitationError,
    WorkspaceInvitationUnavailableError,
    WorkspaceMemberAlreadyExistsError,
    accept_workspace_invitation,
    create_workspace_invitation,
    get_workspace_invitation,
    get_workspace_invitation_by_token,
    invitation_status,
    list_workspace_invitations,
    revoke_workspace_invitation,
)

router = APIRouter(tags=["workspace invitations"])


def to_workspace_invitation_response(
    invitation: WorkspaceInvitation,
    *,
    invitation_token: str | None = None,
) -> WorkspaceInvitationResponse:
    """Convert a workspace invitation ORM object to API response."""

    return WorkspaceInvitationResponse(
        id=invitation.id,
        workspace_id=invitation.workspace_id,
        email=invitation.email,
        role=invitation.role,
        status=invitation_status(invitation),
        expires_at=invitation.expires_at,
        accepted_at=invitation.accepted_at,
        revoked_at=invitation.revoked_at,
        created_at=invitation.created_at,
        updated_at=invitation.updated_at,
        invitation_token=invitation_token,
    )


def to_workspace_invitation_public_response(
    invitation: WorkspaceInvitation,
) -> WorkspaceInvitationPublicResponse:
    """Convert an invitation to public onboarding-safe fields."""

    return WorkspaceInvitationPublicResponse(
        workspace_id=invitation.workspace_id,
        workspace_name=invitation.workspace.name,
        email=invitation.email,
        role=invitation.role,
        status=invitation_status(invitation),
        expires_at=invitation.expires_at,
    )


@router.post(
    "/workspaces/{workspace_id}/invitations",
    response_model=WorkspaceInvitationResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_workspace_invitation_endpoint(
    workspace_id: UUID,
    payload: WorkspaceInvitationCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> WorkspaceInvitationResponse:
    """Create a workspace invitation when the user can manage the workspace."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
        created = create_workspace_invitation(
            session,
            workspace=workspace,
            invited_by=current_user,
            email=payload.email,
            role=payload.role,
        )
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceMemberAlreadyExistsError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User already belongs to this workspace.",
        ) from error
    except DuplicateWorkspaceInvitationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active invitation already exists for this email.",
        ) from error
    except WorkspaceInvitationError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    create_audit_log(
        session,
        event_type="workspace_invitation.created",
        user=current_user,
        workspace=workspace,
        metadata={
            "invitation_id": str(created.invitation.id),
            "email": created.invitation.email,
            "role": created.invitation.role.value,
            "expires_at": created.invitation.expires_at.isoformat(),
            "email_delivery_status": "pending",
        },
    )
    session.commit()
    session.refresh(created.invitation)
    email_delivery_status = "skipped"
    email_error_code = None
    try:
        email_sent = send_workspace_invitation_email(
            settings,
            recipient_email=created.invitation.email,
            workspace_name=workspace.name,
            inviter_email=current_user.email,
            role=created.invitation.role.value,
            invitation_token=created.token,
        )
        if email_sent:
            email_delivery_status = "sent"
    except EmailDeliveryConfigurationError:
        email_delivery_status = "failed"
        email_error_code = "not_configured"
    except EmailDeliveryError:
        email_delivery_status = "failed"
        email_error_code = "delivery_failed"

    create_audit_log(
        session,
        event_type="workspace_invitation.email_delivery",
        user=current_user,
        workspace=workspace,
        metadata={
            "invitation_id": str(created.invitation.id),
            "email": created.invitation.email,
            "status": email_delivery_status,
            "error_code": email_error_code,
        },
    )
    session.commit()
    session.refresh(created.invitation)
    return to_workspace_invitation_response(
        created.invitation,
        invitation_token=created.token,
    )


@router.get(
    "/workspaces/{workspace_id}/invitations",
    response_model=list[WorkspaceInvitationResponse],
)
def list_workspace_invitations_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[WorkspaceInvitationResponse]:
    """List invitations for a workspace admin."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    invitations = list_workspace_invitations(session, workspace)
    return [to_workspace_invitation_response(invitation) for invitation in invitations]


@router.delete(
    "/workspaces/{workspace_id}/invitations/{invitation_id}",
    response_model=WorkspaceInvitationResponse,
)
def revoke_workspace_invitation_endpoint(
    workspace_id: UUID,
    invitation_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceInvitationResponse:
    """Revoke a pending workspace invitation."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    invitation = get_workspace_invitation(
        session,
        workspace,
        invitation_id,
        for_update=True,
    )
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace invitation was not found.",
        )
    try:
        revoked_invitation = revoke_workspace_invitation(session, invitation)
    except WorkspaceInvitationUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Invitation is no longer revokable.",
        ) from error

    create_audit_log(
        session,
        event_type="workspace_invitation.revoked",
        user=current_user,
        workspace=workspace,
        metadata={
            "invitation_id": str(revoked_invitation.id),
            "email": revoked_invitation.email,
        },
    )
    session.commit()
    session.refresh(revoked_invitation)
    return to_workspace_invitation_response(revoked_invitation)


@router.get(
    "/workspace-invitations/{invitation_token}",
    response_model=WorkspaceInvitationPublicResponse,
)
def get_workspace_invitation_by_token_endpoint(
    invitation_token: str,
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceInvitationPublicResponse:
    """Return public invitation details for onboarding."""

    invitation = get_workspace_invitation_by_token(session, invitation_token)
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace invitation was not found.",
        )
    return to_workspace_invitation_public_response(invitation)


@router.post(
    "/workspace-invitations/{invitation_token}/accept",
    response_model=WorkspaceInvitationAcceptResponse,
)
def accept_workspace_invitation_endpoint(
    invitation_token: str,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceInvitationAcceptResponse:
    """Accept a workspace invitation as the authenticated invited user."""

    invitation = get_workspace_invitation_by_token(
        session,
        invitation_token,
        for_update=True,
    )
    if invitation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace invitation was not found.",
        )
    try:
        membership = accept_workspace_invitation(
            session,
            invitation=invitation,
            user=current_user,
        )
    except WorkspaceInvitationEmailMismatchError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation belongs to a different email address.",
        ) from error
    except WorkspaceInvitationUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Workspace invitation is no longer available.",
        ) from error

    create_audit_log(
        session,
        event_type="workspace_invitation.accepted",
        user=current_user,
        workspace=invitation.workspace,
        metadata={
            "invitation_id": str(invitation.id),
            "role": membership.role.value,
        },
    )
    session.commit()
    session.refresh(invitation)
    return WorkspaceInvitationAcceptResponse(
        workspace=WorkspaceResponse(
            id=invitation.workspace.id,
            name=invitation.workspace.name,
            slug=invitation.workspace.slug,
            role=membership.role,
            response_language=invitation.workspace.response_language,
            improvement_telemetry_enabled=invitation.workspace.improvement_telemetry_enabled,
            llm_schema_sample_sharing_enabled=(
                invitation.workspace.llm_schema_sample_sharing_enabled
            ),
            llm_result_sharing_enabled=(
                invitation.workspace.llm_result_sharing_enabled
            ),
            query_memory_embedding_sharing_enabled=(
                invitation.workspace.query_memory_embedding_sharing_enabled
            ),
        ),
        invitation=to_workspace_invitation_response(invitation),
    )
