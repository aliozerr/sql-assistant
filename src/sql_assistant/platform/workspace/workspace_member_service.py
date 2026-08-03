from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.metadata.database_connection_service import (
    revoke_all_connection_access_for_member,
)
from sql_assistant.platform.models import User, Workspace, WorkspaceMember, WorkspaceRole
from sql_assistant.platform.workspace.session_service import require_workspace_role


class WorkspaceMemberManagementError(ValueError):
    """Raised when a workspace member management action is not allowed."""


class WorkspaceMemberNotFoundError(WorkspaceMemberManagementError):
    """Raised when a workspace member cannot be found."""


class WorkspaceOwnerMutationError(WorkspaceMemberManagementError):
    """Raised when an action would mutate workspace ownership unsafely."""


def list_workspace_members(
    session: Session,
    *,
    actor: User,
    workspace: Workspace,
) -> list[WorkspaceMember]:
    """Return workspace members for workspace admins."""

    require_workspace_role(session, actor, workspace, WorkspaceRole.ADMIN)
    statement = (
        select(WorkspaceMember)
        .join(User)
        .where(WorkspaceMember.workspace_id == workspace.id)
        .order_by(
            WorkspaceMember.role.desc(),
            User.email.asc(),
            WorkspaceMember.created_at.asc(),
        )
    )
    return list(session.scalars(statement).all())


def update_workspace_member_role(
    session: Session,
    *,
    actor: User,
    workspace: Workspace,
    membership_id: UUID,
    role: WorkspaceRole,
) -> WorkspaceMember:
    """Update a non-owner member role when the actor owns the workspace."""

    require_workspace_role(session, actor, workspace, WorkspaceRole.OWNER)
    if role == WorkspaceRole.OWNER:
        raise WorkspaceOwnerMutationError("Workspace ownership cannot be assigned here.")

    membership = get_workspace_member(session, workspace=workspace, membership_id=membership_id)
    if membership is None:
        raise WorkspaceMemberNotFoundError("Workspace member was not found.")
    if membership.role == WorkspaceRole.OWNER:
        raise WorkspaceOwnerMutationError("Workspace owners cannot be changed here.")

    membership.role = role
    session.add(membership)
    session.flush()
    return membership


def remove_workspace_member(
    session: Session,
    *,
    actor: User,
    workspace: Workspace,
    membership_id: UUID,
) -> WorkspaceMember:
    """Remove a non-owner member when the actor owns the workspace.

    The member's database connection access grants are revoked with the
    membership, so re-inviting the same user later does not silently restore
    access to restricted connections.
    """

    require_workspace_role(session, actor, workspace, WorkspaceRole.OWNER)
    membership = get_workspace_member(session, workspace=workspace, membership_id=membership_id)
    if membership is None:
        raise WorkspaceMemberNotFoundError("Workspace member was not found.")
    if membership.role == WorkspaceRole.OWNER:
        raise WorkspaceOwnerMutationError("Workspace owners cannot be removed here.")

    revoke_all_connection_access_for_member(
        session,
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
    )
    session.delete(membership)
    session.flush()
    return membership


def get_workspace_member(
    session: Session,
    *,
    workspace: Workspace,
    membership_id: UUID,
) -> WorkspaceMember | None:
    """Return one workspace membership by id within a workspace."""

    statement = select(WorkspaceMember).where(
        WorkspaceMember.id == membership_id,
        WorkspaceMember.workspace_id == workspace.id,
    )
    return session.scalars(statement).one_or_none()
