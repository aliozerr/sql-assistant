from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from sql_assistant.platform.models import (
    User,
    Workspace,
    WorkspaceInvitation,
    WorkspaceMember,
    WorkspaceRole,
)
from sql_assistant.platform.workspace.session_service import WORKSPACE_ROLE_RANKS

DEFAULT_INVITATION_EXPIRE_DAYS = 7


class WorkspaceInvitationError(ValueError):
    """Base error for workspace invitation workflows."""


class DuplicateWorkspaceInvitationError(WorkspaceInvitationError):
    """Raised when an active invitation already exists for an email."""


class WorkspaceMemberAlreadyExistsError(WorkspaceInvitationError):
    """Raised when the invited email already belongs to the workspace."""


class WorkspaceInvitationNotFoundError(WorkspaceInvitationError):
    """Raised when an invitation token or id cannot be resolved."""


class WorkspaceInvitationUnavailableError(WorkspaceInvitationError):
    """Raised when an invitation is revoked, accepted, or expired."""


class WorkspaceInvitationEmailMismatchError(WorkspaceInvitationError):
    """Raised when the current user does not match an invitation email."""


@dataclass(frozen=True)
class WorkspaceInvitationCreation:
    """Invitation plus the one-time raw token returned to the caller."""

    invitation: WorkspaceInvitation
    token: str


@dataclass(frozen=True)
class WorkspaceInvitationCleanupResult:
    """Summary of expired invitation cleanup work."""

    revoked_count: int
    workspace_counts: dict[UUID, int]
    cleaned_at: datetime
    maintenance_run_id: UUID | None = None


def normalize_invitation_email(email: str) -> str:
    """Normalize email addresses used for workspace invitations."""

    return email.strip().lower()


def create_workspace_invitation(
    session: Session,
    *,
    workspace: Workspace,
    invited_by: User,
    email: str,
    role: WorkspaceRole,
    now: datetime | None = None,
) -> WorkspaceInvitationCreation:
    """Create a workspace invitation with a hashed token."""

    if role == WorkspaceRole.OWNER:
        raise WorkspaceInvitationError("Workspace owner role cannot be invited.")

    normalized_email = normalize_invitation_email(email)
    resolved_now = now or datetime.now(UTC)
    _acquire_invitation_lifecycle_lock(session, workspace.id, normalized_email)
    existing_user = _get_user_by_email(session, normalized_email)
    if existing_user is not None and _get_workspace_member(session, workspace, existing_user):
        raise WorkspaceMemberAlreadyExistsError("User already belongs to this workspace.")

    if _get_active_invitation(session, workspace, normalized_email, now=resolved_now):
        raise DuplicateWorkspaceInvitationError("An active invitation already exists.")

    token = secrets.token_urlsafe(32)
    invitation = WorkspaceInvitation(
        workspace=workspace,
        invited_by_user=invited_by,
        email=normalized_email,
        role=role,
        token_hash=hash_workspace_invitation_token(token),
        expires_at=resolved_now + timedelta(days=DEFAULT_INVITATION_EXPIRE_DAYS),
    )
    session.add(invitation)
    try:
        session.flush()
    except IntegrityError as error:
        raise DuplicateWorkspaceInvitationError("An active invitation already exists.") from error
    return WorkspaceInvitationCreation(invitation=invitation, token=token)


def list_workspace_invitations(
    session: Session,
    workspace: Workspace,
    *,
    now: datetime | None = None,
) -> list[WorkspaceInvitation]:
    """Return active workspace invitations newest first."""

    resolved_now = now or datetime.now(UTC)
    statement = (
        select(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.workspace_id == workspace.id,
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at > resolved_now,
        )
        .order_by(WorkspaceInvitation.created_at.desc(), WorkspaceInvitation.id.desc())
    )
    return list(session.scalars(statement).all())


def get_workspace_invitation(
    session: Session,
    workspace: Workspace,
    invitation_id: UUID,
    *,
    for_update: bool = False,
) -> WorkspaceInvitation | None:
    """Return an invitation inside a workspace by id."""

    statement = select(WorkspaceInvitation).where(
        WorkspaceInvitation.id == invitation_id,
        WorkspaceInvitation.workspace_id == workspace.id,
    )
    if for_update:
        statement = statement.with_for_update()
    return session.scalars(statement).one_or_none()


def get_workspace_invitation_by_token(
    session: Session,
    token: str,
    *,
    for_update: bool = False,
) -> WorkspaceInvitation | None:
    """Return an invitation by raw token without exposing stored token hashes."""

    token_hash = hash_workspace_invitation_token(token)
    statement = select(WorkspaceInvitation).where(WorkspaceInvitation.token_hash == token_hash)
    if for_update:
        statement = statement.with_for_update()
    invitation = session.scalars(statement).one_or_none()
    if invitation is None:
        return None
    if not hmac.compare_digest(invitation.token_hash, token_hash):
        return None
    return invitation


def revoke_workspace_invitation(
    session: Session,
    invitation: WorkspaceInvitation,
    *,
    now: datetime | None = None,
) -> WorkspaceInvitation:
    """Revoke a pending workspace invitation."""

    if invitation.accepted_at is not None:
        raise WorkspaceInvitationUnavailableError("Accepted invitations cannot be revoked.")
    if invitation.revoked_at is None:
        invitation.revoked_at = now or datetime.now(UTC)
    session.add(invitation)
    session.flush()
    return invitation


def cleanup_expired_workspace_invitations(
    session: Session,
    *,
    now: datetime | None = None,
) -> WorkspaceInvitationCleanupResult:
    """Revoke expired pending invitations and return a bounded cleanup summary."""

    resolved_now = now or datetime.now(UTC)
    statement = (
        select(WorkspaceInvitation)
        .where(
            WorkspaceInvitation.accepted_at.is_(None),
            WorkspaceInvitation.revoked_at.is_(None),
            WorkspaceInvitation.expires_at <= resolved_now,
        )
        .order_by(WorkspaceInvitation.workspace_id, WorkspaceInvitation.email)
    )
    expired_invitations = list(session.scalars(statement).all())
    workspace_counts: dict[UUID, int] = {}
    for invitation in expired_invitations:
        _acquire_invitation_lifecycle_lock(session, invitation.workspace_id, invitation.email)
        session.refresh(invitation)
        if (
            invitation.accepted_at is not None
            or invitation.revoked_at is not None
            or _as_utc_aware(invitation.expires_at) > _as_utc_aware(resolved_now)
        ):
            continue
        invitation.revoked_at = resolved_now
        workspace_counts[invitation.workspace_id] = (
            workspace_counts.get(invitation.workspace_id, 0) + 1
        )
        session.add(invitation)
    session.flush()
    # Count only invitations actually revoked in the loop above; the initial query
    # size can overcount when a row was concurrently accepted/revoked/renewed and
    # skipped (the per-email lock + refresh re-check).
    return WorkspaceInvitationCleanupResult(
        revoked_count=sum(workspace_counts.values()),
        workspace_counts=workspace_counts,
        cleaned_at=resolved_now,
    )


def accept_workspace_invitation(
    session: Session,
    *,
    invitation: WorkspaceInvitation,
    user: User,
    now: datetime | None = None,
) -> WorkspaceMember:
    """Accept an invitation and create or upgrade workspace membership."""

    resolved_now = now or datetime.now(UTC)
    if invitation.email != normalize_invitation_email(user.email):
        raise WorkspaceInvitationEmailMismatchError("Invitation email does not match user.")
    _acquire_invitation_lifecycle_lock(session, invitation.workspace_id, invitation.email)
    if invitation_status(invitation, now=resolved_now) != "pending":
        membership = _get_workspace_member(session, invitation.workspace, user)
        if invitation.accepted_by_user_id == user.id and membership is not None:
            return membership
        raise WorkspaceInvitationUnavailableError("Invitation is no longer available.")

    membership = _get_workspace_member(session, invitation.workspace, user)
    if membership is None:
        membership = WorkspaceMember(
            workspace=invitation.workspace,
            user=user,
            role=invitation.role,
        )
        session.add(membership)
    elif WORKSPACE_ROLE_RANKS[membership.role] < WORKSPACE_ROLE_RANKS[invitation.role]:
        membership.role = invitation.role

    invitation.accepted_by_user = user
    invitation.accepted_at = resolved_now
    session.add(invitation)
    try:
        session.flush()
    except IntegrityError as error:
        raise WorkspaceInvitationUnavailableError("Invitation is no longer available.") from error
    return membership


def invitation_status(
    invitation: WorkspaceInvitation,
    *,
    now: datetime | None = None,
) -> str:
    """Return the public lifecycle status for an invitation."""

    resolved_now = _as_utc_aware(now or datetime.now(UTC))
    if invitation.accepted_at is not None:
        return "accepted"
    if invitation.revoked_at is not None:
        return "revoked"
    if _as_utc_aware(invitation.expires_at) <= resolved_now:
        return "expired"
    return "pending"


def hash_workspace_invitation_token(token: str) -> str:
    """Return the stable hash stored for a raw invitation token."""

    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc_aware(value: datetime) -> datetime:
    """Return a timezone-aware UTC datetime for DB backends that drop tzinfo."""

    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _get_user_by_email(session: Session, email: str) -> User | None:
    statement = select(User).where(User.email == email)
    return session.scalars(statement).one_or_none()


def _get_workspace_member(
    session: Session,
    workspace: Workspace,
    user: User,
) -> WorkspaceMember | None:
    statement = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace.id,
        WorkspaceMember.user_id == user.id,
    )
    return session.scalars(statement).one_or_none()


def _get_active_invitation(
    session: Session,
    workspace: Workspace,
    email: str,
    *,
    now: datetime,
) -> WorkspaceInvitation | None:
    statement = select(WorkspaceInvitation).where(
        WorkspaceInvitation.workspace_id == workspace.id,
        WorkspaceInvitation.email == email,
        WorkspaceInvitation.accepted_at.is_(None),
        WorkspaceInvitation.revoked_at.is_(None),
        WorkspaceInvitation.expires_at > now,
    )
    return session.scalars(statement).first()


def _acquire_invitation_lifecycle_lock(
    session: Session,
    workspace_id: UUID,
    email: str,
) -> None:
    """Serialize invitation creation and acceptance for a workspace email."""

    bind = session.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        return
    session.execute(
        text("SELECT pg_advisory_xact_lock(:lock_key)"),
        {"lock_key": _invitation_lifecycle_lock_key(workspace_id, email)},
    )


def _invitation_lifecycle_lock_key(workspace_id: UUID, email: str) -> int:
    """Return a stable signed 64-bit advisory lock key for workspace invitation state."""

    digest = hashlib.sha256(f"{workspace_id}:{normalize_invitation_email(email)}".encode()).digest()
    unsigned_key = int.from_bytes(digest[:8], byteorder="big", signed=False)
    signed_64_bit_limit = 2**63
    if unsigned_key >= signed_64_bit_limit:
        return unsigned_key - 2**64
    return unsigned_key
