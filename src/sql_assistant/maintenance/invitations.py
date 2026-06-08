from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy.orm import Session

from sql_assistant.db.session import SessionLocal
from sql_assistant.platform.audit_service import create_audit_log
from sql_assistant.platform.service import get_workspace_by_id
from sql_assistant.platform.workspace_invitation_service import (
    WorkspaceInvitationCleanupResult,
    cleanup_expired_workspace_invitations,
)


def cleanup_workspace_invitations(
    session: Session,
    *,
    now: datetime | None = None,
    audit: bool = True,
) -> WorkspaceInvitationCleanupResult:
    """Clean up expired invitations, write secretless audit summaries, and commit."""

    result = cleanup_expired_workspace_invitations(session, now=now)
    if audit:
        _audit_invitation_cleanup(session, result)
    session.commit()
    return result


def main(argv: Sequence[str] | None = None) -> None:
    """Run the stale workspace invitation cleanup maintenance command."""

    parser = argparse.ArgumentParser(
        description="Revoke expired pending SQL Assistant workspace invitations.",
    )
    parser.add_argument(
        "--no-audit",
        action="store_true",
        help="Skip workspace-scoped audit summary records.",
    )
    args = parser.parse_args(argv)

    with SessionLocal() as session:
        result = cleanup_workspace_invitations(session, audit=not args.no_audit)

    print(
        json.dumps(
            {
                "revoked_count": result.revoked_count,
                "workspace_counts": {
                    str(workspace_id): count
                    for workspace_id, count in sorted(
                        result.workspace_counts.items(),
                        key=lambda item: str(item[0]),
                    )
                },
            },
            sort_keys=True,
        )
    )


def _audit_invitation_cleanup(
    session: Session,
    result: WorkspaceInvitationCleanupResult,
) -> None:
    for workspace_id, revoked_count in sorted(
        result.workspace_counts.items(),
        key=lambda item: str(item[0]),
    ):
        workspace = get_workspace_by_id(session, workspace_id)
        if workspace is None:
            continue
        create_audit_log(
            session,
            event_type="workspace_invitation.cleanup",
            workspace=workspace,
            metadata={
                "revoked_count": revoked_count,
                "cleaned_at": result.cleaned_at.isoformat(),
            },
        )
