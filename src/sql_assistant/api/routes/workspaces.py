from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_user_workspace_role,
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
    to_workspace_response,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.db.session import get_db_session
from sql_assistant.platform.models import User, WorkspaceMember, WorkspaceRole
from sql_assistant.platform.observability.audit_service import create_audit_log
from sql_assistant.platform.schemas import (
    WorkspaceCreateRequest,
    WorkspaceMemberResponse,
    WorkspaceMemberRoleUpdateRequest,
    WorkspaceResponse,
    WorkspaceUpdateRequest,
)
from sql_assistant.platform.workspace.service import (
    DuplicateWorkspaceSlugError,
    create_workspace,
    delete_workspace,
    list_user_workspaces,
    update_workspace_improvement_telemetry_enabled,
    update_workspace_llm_data_sharing,
    update_workspace_response_language,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
)
from sql_assistant.platform.workspace.workspace_member_service import (
    WorkspaceMemberNotFoundError,
    WorkspaceOwnerMutationError,
    list_workspace_members,
    remove_workspace_member,
    update_workspace_member_role,
)

router = APIRouter(prefix="/workspaces", tags=["workspaces"])


@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
def create_workspace_endpoint(
    payload: WorkspaceCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceResponse:
    """Create a workspace owned by the current user."""

    try:
        workspace = create_workspace(
            session,
            owner=current_user,
            name=payload.name,
            slug=payload.slug,
        )
    except DuplicateWorkspaceSlugError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A workspace with this slug already exists.",
        ) from error

    create_audit_log(
        session,
        event_type="workspace.created",
        user=current_user,
        workspace=workspace,
        metadata={"slug": workspace.slug},
    )
    session.commit()
    session.refresh(workspace)
    return to_workspace_response(workspace, current_user)


@router.get("", response_model=list[WorkspaceResponse])
def list_workspaces_endpoint(
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[WorkspaceResponse]:
    """List workspaces where the current user has membership."""

    workspaces = list_user_workspaces(session, current_user)
    return [to_workspace_response(workspace, current_user) for workspace in workspaces]


@router.patch("/{workspace_id}", response_model=WorkspaceResponse)
def update_workspace_endpoint(
    workspace_id: UUID,
    payload: WorkspaceUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceResponse:
    """Update owner-controlled workspace behavior and data-sharing settings."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        workspace_role = get_user_workspace_role(workspace, current_user)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this workspace.",
        ) from error

    if workspace_role != WorkspaceRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace owners can update workspace settings.",
        )

    audit_metadata: dict[str, object] = {}
    if payload.response_language is not None:
        update_workspace_response_language(session, workspace, payload.response_language)
        audit_metadata["response_language"] = workspace.response_language.value
    if payload.improvement_telemetry_enabled is not None:
        update_workspace_improvement_telemetry_enabled(
            session, workspace, payload.improvement_telemetry_enabled
        )
        audit_metadata["improvement_telemetry_enabled"] = (
            workspace.improvement_telemetry_enabled
        )
    if any(
        value is not None
        for value in (
            payload.llm_schema_sample_sharing_enabled,
            payload.llm_result_sharing_enabled,
            payload.query_memory_embedding_sharing_enabled,
        )
    ):
        update_workspace_llm_data_sharing(
            session,
            workspace,
            schema_samples=payload.llm_schema_sample_sharing_enabled,
            query_results=payload.llm_result_sharing_enabled,
            query_memory_embeddings=(
                payload.query_memory_embedding_sharing_enabled
            ),
        )
        audit_metadata.update(
            {
                "llm_schema_sample_sharing_enabled": (
                    workspace.llm_schema_sample_sharing_enabled
                ),
                "llm_result_sharing_enabled": workspace.llm_result_sharing_enabled,
                "query_memory_embedding_sharing_enabled": (
                    workspace.query_memory_embedding_sharing_enabled
                ),
            }
        )
    create_audit_log(
        session,
        event_type="workspace.settings_updated",
        user=current_user,
        workspace=workspace,
        metadata=audit_metadata,
    )
    session.commit()
    session.refresh(workspace)
    return to_workspace_response(workspace, current_user)


@router.get("/{workspace_id}/members", response_model=list[WorkspaceMemberResponse])
def list_workspace_members_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> list[WorkspaceMemberResponse]:
    """List workspace members for workspace admins."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        members = list_workspace_members(session, actor=current_user, workspace=workspace)
    except (WorkspaceAccessError, WorkspaceRoleError) as error:
        raise_workspace_forbidden_error(error)

    return [to_workspace_member_response(member) for member in members]


@router.patch(
    "/{workspace_id}/members/{membership_id}",
    response_model=WorkspaceMemberResponse,
)
def update_workspace_member_role_endpoint(
    workspace_id: UUID,
    membership_id: UUID,
    payload: WorkspaceMemberRoleUpdateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceMemberResponse:
    """Update a non-owner workspace member role as a workspace owner."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        member = update_workspace_member_role(
            session,
            actor=current_user,
            workspace=workspace,
            membership_id=membership_id,
            role=payload.role,
        )
    except (WorkspaceAccessError, WorkspaceRoleError) as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceMemberNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace member was not found.",
        ) from error
    except WorkspaceOwnerMutationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    create_audit_log(
        session,
        event_type="workspace_member.role_changed",
        user=current_user,
        workspace=workspace,
        metadata={
            "membership_id": str(member.id),
            "user_id": str(member.user_id),
            "email": member.user.email,
            "role": member.role.value,
        },
    )
    session.commit()
    session.refresh(member)
    return to_workspace_member_response(member)


@router.delete(
    "/{workspace_id}/members/{membership_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def remove_workspace_member_endpoint(
    workspace_id: UUID,
    membership_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Remove a non-owner workspace member as a workspace owner."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        member = remove_workspace_member(
            session,
            actor=current_user,
            workspace=workspace,
            membership_id=membership_id,
        )
    except (WorkspaceAccessError, WorkspaceRoleError) as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceMemberNotFoundError as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace member was not found.",
        ) from error
    except WorkspaceOwnerMutationError as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    create_audit_log(
        session,
        event_type="workspace_member.removed",
        user=current_user,
        workspace=workspace,
        metadata={
            "membership_id": str(member.id),
            "user_id": str(member.user_id),
            "email": member.user.email,
            "role": member.role.value,
        },
    )
    session.commit()


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workspace_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> None:
    """Delete a workspace when the current user is its owner."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        workspace_role = get_user_workspace_role(workspace, current_user)
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this workspace.",
        ) from error

    if workspace_role != WorkspaceRole.OWNER:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only workspace owners can delete workspaces.",
        )

    create_audit_log(
        session,
        event_type="workspace.deleted",
        user=current_user,
        metadata={"workspace_id": str(workspace.id), "slug": workspace.slug},
    )
    delete_workspace(session, workspace)
    session.commit()


def to_workspace_member_response(member: WorkspaceMember) -> WorkspaceMemberResponse:
    """Convert workspace membership ORM data to an admin-safe response."""

    return WorkspaceMemberResponse(
        id=member.id,
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        email=member.user.email,
        full_name=member.user.full_name,
        role=member.role,
        created_at=member.created_at,
        updated_at=member.updated_at,
    )
