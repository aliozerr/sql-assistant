from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from sql_assistant.auth.service import get_user_by_email
from sql_assistant.db.session import get_session_factory
from sql_assistant.platform.admin.role_service import set_platform_role
from sql_assistant.platform.models import PlatformRole
from sql_assistant.platform.observability.audit_service import create_audit_log

# The roles this maintenance command is allowed to assign. ``user`` revokes any
# platform privilege; ``admin``/``platform_auditor`` grant console access. This
# is the ONLY path to become a platform admin — there is deliberately no HTTP
# endpoint that grants ADMIN.
GRANTABLE_ROLES: dict[str, PlatformRole] = {
    PlatformRole.ADMIN.value: PlatformRole.ADMIN,
    PlatformRole.PLATFORM_AUDITOR.value: PlatformRole.PLATFORM_AUDITOR,
    PlatformRole.USER.value: PlatformRole.USER,
}

AUDIT_EVENT_TYPE = "platform_admin.role_changed"


class PlatformRoleGrantError(RuntimeError):
    """Raised when a platform role cannot be assigned (e.g. unknown email)."""


@dataclass(frozen=True)
class PlatformRoleGrantResult:
    """Outcome of assigning a platform role from the maintenance CLI."""

    user_id: UUID
    email: str
    previous_role: PlatformRole
    new_role: PlatformRole


def set_platform_role_by_email(
    session: Session,
    *,
    email: str,
    role: PlatformRole,
) -> PlatformRoleGrantResult:
    """Assign a platform role to the user with ``email`` and audit the change.

    Commits the transaction. Raises :class:`PlatformRoleGrantError` when no user
    matches the email so the caller can report a clear failure.
    """

    user = get_user_by_email(session, email)
    if user is None:
        raise PlatformRoleGrantError(f"No user found for email {email!r}.")

    previous_role = user.platform_role
    set_platform_role(session, user=user, role=role)
    # No HTTP actor exists for a maintenance run, so the audit entry is scoped to
    # the affected user (filterable by user_id in the console) with the role
    # transition recorded in metadata.
    create_audit_log(
        session,
        event_type=AUDIT_EVENT_TYPE,
        user=user,
        metadata={
            "target_user_id": str(user.id),
            "previous_role": previous_role.value,
            "new_role": role.value,
        },
    )
    session.commit()
    return PlatformRoleGrantResult(
        user_id=user.id,
        email=user.email,
        previous_role=previous_role,
        new_role=role,
    )


def main(argv: Sequence[str] | None = None) -> None:
    """Grant or revoke a platform role for a user by email address."""

    parser = argparse.ArgumentParser(
        description=(
            "Assign a platform role to a SQL Assistant user by email. Use "
            "--role user to revoke platform privileges. This is the only way "
            "to grant the platform admin role."
        )
    )
    parser.add_argument("--email", required=True, help="Email address of the target user.")
    parser.add_argument(
        "--role",
        required=True,
        choices=sorted(GRANTABLE_ROLES),
        help="Platform role to assign (use 'user' to revoke platform access).",
    )
    args = parser.parse_args(argv)

    role = GRANTABLE_ROLES[args.role]
    with get_session_factory()() as session:
        try:
            result = set_platform_role_by_email(session, email=args.email, role=role)
        except PlatformRoleGrantError as error:
            print(str(error), file=sys.stderr)
            raise SystemExit(1) from error

    print(
        json.dumps(
            {
                "user_id": str(result.user_id),
                "email": result.email,
                "previous_role": result.previous_role.value,
                "new_role": result.new_role.value,
            },
            sort_keys=True,
        )
    )
