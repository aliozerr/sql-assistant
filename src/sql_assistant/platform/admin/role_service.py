from __future__ import annotations

from sqlalchemy.orm import Session

from sql_assistant.platform.models import PlatformRole, User


class PlatformRoleError(ValueError):
    """Raised when a platform role change is not allowed."""


def set_platform_role(session: Session, *, user: User, role: PlatformRole) -> User:
    """Set a user's platform role and flush the change into the transaction.

    Low-level primitive shared by the maintenance CLI (which may assign any
    role, including ``ADMIN``) and the auditor grant/revoke endpoint (which is
    restricted to the auditor role by the wrappers below).
    """

    user.platform_role = role
    session.add(user)
    session.flush()
    return user


def grant_platform_auditor(session: Session, *, user: User) -> User:
    """Grant the read-only platform auditor role to a user.

    Refuses to touch an existing platform administrator so this endpoint can
    never be used to demote an admin. Granting an already-auditor user is
    idempotent.
    """

    if user.platform_role == PlatformRole.ADMIN:
        raise PlatformRoleError("A platform administrator's role cannot be changed here.")
    return set_platform_role(session, user=user, role=PlatformRole.PLATFORM_AUDITOR)


def revoke_platform_auditor(session: Session, *, user: User) -> User:
    """Revoke the platform auditor role, returning the user to an ordinary user.

    Refuses to touch a platform administrator (an admin is not an auditor and
    must not be demoted through this endpoint). Revoking from an ordinary user
    is idempotent.
    """

    if user.platform_role == PlatformRole.ADMIN:
        raise PlatformRoleError("A platform administrator's role cannot be changed here.")
    return set_platform_role(session, user=user, role=PlatformRole.USER)
