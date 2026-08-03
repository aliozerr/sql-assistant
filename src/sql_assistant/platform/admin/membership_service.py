from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sql_assistant.platform.metadata.database_connection_service import (
    revoke_all_connection_access_for_member,
)
from sql_assistant.platform.models import WorkspaceMember, WorkspaceRole


class WorkspaceMembershipError(ValueError):
    """Raised when a platform membership action is not allowed."""


class MembershipNotFoundError(WorkspaceMembershipError):
    """Raised when the requested workspace membership does not exist."""


class LastOwnerRemovalError(WorkspaceMembershipError):
    """Raised when removing a membership would leave a workspace ownerless."""


@dataclass(frozen=True)
class RemovedMembership:
    """Details of a removed membership, captured before the row is deleted."""

    membership_id: UUID
    workspace_id: UUID
    user_id: UUID
    role: WorkspaceRole


def remove_workspace_membership(
    session: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
) -> RemovedMembership:
    """Remove one user's membership from a workspace, guarding the last owner.

    Fail-closed on ownership: if the membership is the workspace's only remaining
    owner, the removal is refused so a workspace can never be left without an
    owner. Returns the removed membership's identifiers for audit logging.

    The user's database connection access grants are revoked with the
    membership, so re-adding them later does not silently restore access to
    restricted connections.
    """

    membership = session.scalars(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == user_id,
        )
    ).one_or_none()
    if membership is None:
        raise MembershipNotFoundError("Workspace membership was not found.")

    if membership.role == WorkspaceRole.OWNER:
        owner_count = int(
            session.scalar(
                select(func.count(WorkspaceMember.id)).where(
                    WorkspaceMember.workspace_id == workspace_id,
                    WorkspaceMember.role == WorkspaceRole.OWNER,
                )
            )
            or 0
        )
        if owner_count <= 1:
            raise LastOwnerRemovalError(
                "The last owner of a workspace cannot be removed."
            )

    removed = RemovedMembership(
        membership_id=membership.id,
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
        role=membership.role,
    )
    revoke_all_connection_access_for_member(
        session,
        workspace_id=membership.workspace_id,
        user_id=membership.user_id,
    )
    session.delete(membership)
    session.flush()
    return removed
