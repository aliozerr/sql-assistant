from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.db.base import Base
from sql_assistant.maintenance.invitations import (
    cleanup_workspace_invitations,
)
from sql_assistant.maintenance.invitations import (
    main as invitations_main,
)
from sql_assistant.platform.models import (
    AuditLog,
    MaintenanceRun,
    MaintenanceRunStatus,
    WorkspaceRole,
)
from sql_assistant.platform.workspace.service import create_workspace
from sql_assistant.platform.workspace.workspace_invitation_service import (
    _invitation_lifecycle_lock_key,
    accept_workspace_invitation,
    cleanup_expired_workspace_invitations,
    create_workspace_invitation,
    list_workspace_invitations,
    revoke_workspace_invitation,
)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


def test_invitation_lifecycle_lock_key_normalizes_email() -> None:
    workspace_id = UUID("00000000-0000-0000-0000-000000000123")

    assert _invitation_lifecycle_lock_key(
        workspace_id,
        " Member@Example.com ",
    ) == _invitation_lifecycle_lock_key(workspace_id, "member@example.com")


def test_invitation_lifecycle_lock_key_fits_postgres_bigint() -> None:
    workspace_id = UUID("00000000-0000-0000-0000-000000000123")
    lock_key = _invitation_lifecycle_lock_key(workspace_id, "member@example.com")

    assert -(2**63) <= lock_key < 2**63


def test_cleanup_expired_workspace_invitations_revokes_only_pending_expired(
    session: Session,
) -> None:
    owner = create_user(session, email="owner@example.com", password="Correct-password1!")
    accepted_user = create_user(
        session,
        email="accepted@example.com",
        password="Correct-password1!",
    )
    workspace = create_workspace(session, owner=owner, name="Cleanup Workspace")
    now = datetime(2026, 6, 8, tzinfo=UTC)
    expired_pending = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="expired@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=8),
    ).invitation
    active_pending = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="active@example.com",
        role=WorkspaceRole.MEMBER,
        now=now,
    ).invitation
    accepted_invitation = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="accepted@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=8),
    ).invitation
    revoked_invitation = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="revoked@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=8),
    ).invitation
    accept_workspace_invitation(
        session,
        invitation=accepted_invitation,
        user=accepted_user,
        now=now - timedelta(days=7),
    )
    revoke_workspace_invitation(
        session,
        revoked_invitation,
        now=now - timedelta(days=6),
    )

    result = cleanup_expired_workspace_invitations(session, now=now)
    second_result = cleanup_expired_workspace_invitations(session, now=now)

    assert result.revoked_count == 1
    assert result.workspace_counts == {workspace.id: 1}
    assert result.cleaned_at == now
    assert expired_pending.revoked_at == now
    assert active_pending.revoked_at is None
    assert accepted_invitation.revoked_at is None
    assert revoked_invitation.revoked_at == now - timedelta(days=6)
    assert second_result.revoked_count == 0
    assert second_result.workspace_counts == {}


def test_cleanup_expired_workspace_invitations_uses_lifecycle_lock(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Cleanup Lock")
    now = datetime(2026, 6, 8, tzinfo=UTC)
    create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="expired@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=8),
    )
    lock_calls: list[tuple[UUID, str]] = []

    def record_lock(lock_session: Session, workspace_id: UUID, email: str) -> None:
        assert lock_session is session
        lock_calls.append((workspace_id, email))

    monkeypatch.setattr(
        "sql_assistant.platform.workspace.workspace_invitation_service."
        "_acquire_invitation_lifecycle_lock",
        record_lock,
    )

    cleanup_expired_workspace_invitations(session, now=now)

    assert lock_calls == [(workspace.id, "expired@example.com")]


def test_cleanup_workspace_invitations_command_commits_and_audits(
    session: Session,
) -> None:
    owner = create_user(session, email="owner@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=owner, name="Command Cleanup")
    now = datetime(2026, 6, 8, tzinfo=UTC)
    invitation = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="expired@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=8),
    ).invitation

    result = cleanup_workspace_invitations(session, now=now)

    assert result.revoked_count == 1
    assert result.maintenance_run_id is not None
    session.refresh(invitation)
    assert invitation.revoked_at == now.replace(tzinfo=None)
    audit_log = (
        session.query(AuditLog)
        .filter_by(
            event_type="workspace_invitation.cleanup",
        )
        .one()
    )
    assert audit_log.user_id is None
    assert audit_log.workspace_id == workspace.id
    assert audit_log.metadata_json == {
        "revoked_count": 1,
        "cleaned_at": now.isoformat(),
    }
    maintenance_run = session.get(MaintenanceRun, result.maintenance_run_id)
    assert maintenance_run is not None
    assert maintenance_run.workspace_id is None
    assert maintenance_run.task_name == "workspace_invitation_cleanup"
    assert maintenance_run.status == MaintenanceRunStatus.SUCCEEDED
    assert maintenance_run.completed_at == now.replace(tzinfo=None)
    assert maintenance_run.summary_json == {
        "revoked_count": 1,
        "workspace_count": 1,
    }
    assert maintenance_run.metadata_json == {"audit": True}


def test_cleanup_workspace_invitations_cli_rejects_no_audit() -> None:
    with pytest.raises(SystemExit):
        invitations_main(["--no-audit"])


def test_list_workspace_invitations_returns_only_active_pending(
    session: Session,
) -> None:
    owner = create_user(session, email="owner@example.com", password="Correct-password1!")
    accepted_user = create_user(
        session,
        email="accepted@example.com",
        password="Correct-password1!",
    )
    workspace = create_workspace(session, owner=owner, name="Invitation List")
    now = datetime(2026, 6, 8, tzinfo=UTC)
    active_invitation = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="active@example.com",
        role=WorkspaceRole.MEMBER,
        now=now,
    ).invitation
    expired_invitation = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="expired@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=8),
    ).invitation
    accepted_invitation = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="accepted@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=1),
    ).invitation
    revoked_invitation = create_workspace_invitation(
        session,
        workspace=workspace,
        invited_by=owner,
        email="revoked@example.com",
        role=WorkspaceRole.MEMBER,
        now=now - timedelta(days=1),
    ).invitation
    accept_workspace_invitation(
        session,
        invitation=accepted_invitation,
        user=accepted_user,
        now=now,
    )
    revoke_workspace_invitation(session, revoked_invitation, now=now)

    invitations = list_workspace_invitations(session, workspace, now=now)

    assert invitations == [active_invitation]
    assert expired_invitation not in invitations
    assert accepted_invitation not in invitations
    assert revoked_invitation not in invitations
