from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from sql_assistant.core.config import LOCAL_APP_ENVS, Settings
from sql_assistant.core.crypto import decrypt_secret, encrypt_secret
from sql_assistant.platform.models import (
    DatabaseConnection,
    DatabaseConnectionMemberAccess,
    DatabaseProviderType,
    User,
    Workspace,
    WorkspaceMember,
    WorkspaceRole,
)

_WORKSPACE_MANAGER_ROLES = frozenset({WorkspaceRole.OWNER, WorkspaceRole.ADMIN})


class DuplicateDatabaseConnectionNameError(ValueError):
    """Raised when a database connection name already exists in a workspace."""


class UnsupportedDatabaseProviderError(ValueError):
    """Raised when a database provider cannot be used for connections."""


class ConnectionAccessError(ValueError):
    """Base error for database connection access-grant management."""


class ConnectionAccessMemberNotFoundError(ConnectionAccessError):
    """Raised when a grant targets a user who is not a workspace member."""


class ConnectionAccessGrantNotFoundError(ConnectionAccessError):
    """Raised when revoking a grant that does not exist."""


class SQLiteDatabasePathError(ValueError):
    """Raised when a SQLite connection points outside the allowed data directory."""


# Providers that have a SQLAlchemy URL/driver mapping and a read-only session
# configuration in query_execution_service. MSSQL is intentionally excluded.
SUPPORTED_DATABASE_PROVIDERS = frozenset(
    {
        DatabaseProviderType.POSTGRESQL,
        DatabaseProviderType.MYSQL,
        DatabaseProviderType.SQLITE,
    }
)

# SQLAlchemy opens a private in-memory database for both spellings, so no file
# is touched and there is nothing to confine.
SQLITE_MEMORY_DATABASE_NAMES = frozenset({"", ":memory:"})


def _ensure_supported_provider(provider_type: DatabaseProviderType) -> None:
    if provider_type not in SUPPORTED_DATABASE_PROVIDERS:
        raise UnsupportedDatabaseProviderError(
            f"Database provider '{provider_type.value}' is not supported."
        )


def resolve_sqlite_database_path(database_name: str, settings: Settings) -> str:
    """Return the file path a SQLite connection may open, or raise.

    A hosted ``sqlite`` connection names a file on the API host, so an
    unconfined ``database_name`` lets a workspace admin read any
    server-readable file (``/etc/passwd``, another tenant's database file).
    When ``SQLITE_DATA_DIRECTORY`` is configured every file-backed connection is
    confined to it: a relative name resolves inside it, and the fully resolved
    path — symlinks and ``..`` included — must stay under it. Without the
    setting, local/test environments keep today's unconfined behavior and every
    other ``APP_ENV`` fails closed.

    Raises:
        SQLiteDatabasePathError: when the path is not allowed.
    """

    candidate = database_name.strip()
    if candidate in SQLITE_MEMORY_DATABASE_NAMES:
        return candidate
    # A ``file:`` URI carries its own parameters (``?mode=ro``, ``?vfs=``) that
    # would ride past the path checks below, so it is never accepted.
    if candidate.lower().startswith("file:"):
        raise SQLiteDatabasePathError("SQLite URI filenames are not allowed.")

    configured_directory = (settings.sqlite_data_directory or "").strip()
    if not configured_directory:
        if settings.app_env.lower() in LOCAL_APP_ENVS:
            return candidate
        raise SQLiteDatabasePathError(
            "SQLite database files require SQLITE_DATA_DIRECTORY to be configured."
        )

    allowed_root = Path(configured_directory).expanduser().resolve()
    resolved_path = Path(candidate).expanduser()
    if not resolved_path.is_absolute():
        resolved_path = allowed_root / resolved_path
    resolved_path = resolved_path.resolve()
    if allowed_root not in resolved_path.parents:
        raise SQLiteDatabasePathError(
            "SQLite database path must stay inside the configured SQLite data directory."
        )
    return str(resolved_path)


def _ensure_allowed_database_name(
    provider_type: DatabaseProviderType,
    database_name: str,
    settings: Settings,
) -> None:
    """Reject a stored connection whose SQLite path escapes the data directory."""

    if provider_type == DatabaseProviderType.SQLITE:
        resolve_sqlite_database_path(database_name, settings)


def normalize_database_connection_name(name: str) -> str:
    """Normalize a user-facing database connection name for storage."""

    return " ".join(name.strip().split())


def get_database_connection_by_name(
    session: Session,
    workspace: Workspace,
    name: str,
) -> DatabaseConnection | None:
    """Return a database connection by workspace and normalized name."""

    normalized_name = normalize_database_connection_name(name)
    statement = select(DatabaseConnection).where(
        DatabaseConnection.workspace_id == workspace.id,
        DatabaseConnection.name == normalized_name,
    )
    return session.scalars(statement).one_or_none()


def get_database_connection(
    session: Session,
    workspace: Workspace,
    database_connection_id: UUID,
) -> DatabaseConnection | None:
    """Return a database connection by workspace and id."""

    statement = select(DatabaseConnection).where(
        DatabaseConnection.workspace_id == workspace.id,
        DatabaseConnection.id == database_connection_id,
    )
    return session.scalars(statement).one_or_none()


def create_database_connection(
    session: Session,
    workspace: Workspace,
    settings: Settings,
    name: str,
    provider_type: DatabaseProviderType,
    database_name: str,
    host: str | None = None,
    port: int | None = None,
    username: str | None = None,
    password: str | None = None,
    ssl_mode: str | None = None,
    connection_options: dict[str, object] | None = None,
) -> DatabaseConnection:
    """Create an encrypted database connection in a workspace."""

    _ensure_supported_provider(provider_type)
    _ensure_allowed_database_name(provider_type, database_name, settings)
    normalized_name = normalize_database_connection_name(name)
    if get_database_connection_by_name(session, workspace, normalized_name) is not None:
        raise DuplicateDatabaseConnectionNameError(
            "A database connection with this name already exists."
        )

    connection = DatabaseConnection(
        workspace=workspace,
        name=normalized_name,
        provider_type=provider_type,
        host=host,
        port=port,
        database_name=database_name,
        username=username,
        encrypted_password=encrypt_secret(password, settings) if password else None,
        ssl_mode=ssl_mode,
        connection_options_json=connection_options or {},
    )
    session.add(connection)
    session.flush()
    return connection


def update_database_connection(
    session: Session,
    connection: DatabaseConnection,
    workspace: Workspace,
    settings: Settings,
    name: str,
    provider_type: DatabaseProviderType,
    database_name: str,
    host: str | None = None,
    port: int | None = None,
    username: str | None = None,
    password: str | None = None,
    ssl_mode: str | None = None,
    connection_options: dict[str, object] | None = None,
) -> DatabaseConnection:
    """Update an encrypted database connection in a workspace."""

    _ensure_supported_provider(provider_type)
    _ensure_allowed_database_name(provider_type, database_name, settings)
    normalized_name = normalize_database_connection_name(name)
    existing_connection = get_database_connection_by_name(session, workspace, normalized_name)
    if existing_connection is not None and existing_connection.id != connection.id:
        raise DuplicateDatabaseConnectionNameError(
            "A database connection with this name already exists."
        )

    connection.name = normalized_name
    connection.provider_type = provider_type
    connection.database_name = database_name
    connection.host = host
    connection.port = port
    connection.username = username
    connection.ssl_mode = ssl_mode
    connection.connection_options_json = connection_options or {}
    if provider_type == DatabaseProviderType.SQLITE:
        connection.encrypted_password = None
    elif password is not None:
        connection.encrypted_password = encrypt_secret(password, settings)

    session.flush()
    # Host/credentials may have changed; drop any cached engine so the next
    # query rebuilds it from the updated connection details.
    from sql_assistant.platform.query.query_execution_service import evict_user_database_engines

    evict_user_database_engines(connection.id)
    return connection


def list_database_connections(
    session: Session,
    workspace: Workspace,
) -> list[DatabaseConnection]:
    """Return active database connections for a workspace."""

    statement = (
        select(DatabaseConnection)
        .where(
            DatabaseConnection.workspace_id == workspace.id,
            DatabaseConnection.is_active.is_(True),
        )
        .order_by(DatabaseConnection.created_at)
    )
    return list(session.scalars(statement).all())


def _get_workspace_membership(
    session: Session,
    workspace: Workspace,
    user_id: UUID,
) -> WorkspaceMember | None:
    """Return a user's membership row in a workspace when it exists."""

    statement = select(WorkspaceMember).where(
        WorkspaceMember.workspace_id == workspace.id,
        WorkspaceMember.user_id == user_id,
    )
    return session.scalars(statement).one_or_none()


def _is_workspace_manager(membership: WorkspaceMember | None) -> bool:
    """Return whether a membership grants owner/admin management rights."""

    return membership is not None and membership.role in _WORKSPACE_MANAGER_ROLES


def _has_connection_grant(
    session: Session,
    database_connection_id: UUID,
    user_id: UUID,
) -> bool:
    """Return whether an explicit access grant exists for a member."""

    statement = select(DatabaseConnectionMemberAccess.id).where(
        DatabaseConnectionMemberAccess.database_connection_id == database_connection_id,
        DatabaseConnectionMemberAccess.user_id == user_id,
    )
    return session.scalars(statement).first() is not None


def user_can_access_connection(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    connection: DatabaseConnection,
    membership: WorkspaceMember | None = None,
) -> bool:
    """Return whether a user may see and query through a connection.

    This is the single authorization predicate every read/execute path routes
    through. Unrestricted connections are accessible to any workspace member;
    restricted connections are accessible only to owners/admins and explicitly
    granted members.
    """

    if not connection.access_restricted:
        return True
    resolved_membership = (
        membership
        if membership is not None
        else _get_workspace_membership(session, workspace, user.id)
    )
    if resolved_membership is None:
        return False
    if _is_workspace_manager(resolved_membership):
        return True
    return _has_connection_grant(session, connection.id, user.id)


def get_accessible_database_connection(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    database_connection_id: UUID,
    membership: WorkspaceMember | None = None,
) -> DatabaseConnection | None:
    """Return a connection only when the user is allowed to access it.

    Returns ``None`` both when the connection does not exist and when it exists
    but the user lacks access, so callers can fail closed with a single 404 that
    never distinguishes the two cases.
    """

    connection = get_database_connection(session, workspace, database_connection_id)
    if connection is None:
        return None
    if not user_can_access_connection(
        session,
        user=user,
        workspace=workspace,
        connection=connection,
        membership=membership,
    ):
        return None
    return connection


def list_accessible_database_connections(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    membership: WorkspaceMember | None = None,
) -> list[DatabaseConnection]:
    """Return active connections the user may access, restrictions applied."""

    resolved_membership = (
        membership
        if membership is not None
        else _get_workspace_membership(session, workspace, user.id)
    )
    statement = (
        select(DatabaseConnection)
        .where(
            DatabaseConnection.workspace_id == workspace.id,
            DatabaseConnection.is_active.is_(True),
        )
        .order_by(DatabaseConnection.created_at)
    )
    if not _is_workspace_manager(resolved_membership):
        granted = (
            select(DatabaseConnectionMemberAccess.id)
            .where(
                DatabaseConnectionMemberAccess.database_connection_id == DatabaseConnection.id,
                DatabaseConnectionMemberAccess.user_id == user.id,
            )
            .exists()
        )
        statement = statement.where(
            or_(DatabaseConnection.access_restricted.is_(False), granted)
        )
    return list(session.scalars(statement).all())


def filter_accessible_connection_ids(
    session: Session,
    *,
    user: User,
    workspace: Workspace,
    connection_ids: Iterable[UUID],
    membership: WorkspaceMember | None = None,
) -> set[UUID]:
    """Return the subset of the given connection ids the user may access.

    Used to fail closed when filtering resources (saved reports, schedules) that
    reference a connection by id without loading each connection separately.
    """

    candidate_ids = set(connection_ids)
    if not candidate_ids:
        return set()
    resolved_membership = (
        membership
        if membership is not None
        else _get_workspace_membership(session, workspace, user.id)
    )
    if _is_workspace_manager(resolved_membership):
        return candidate_ids
    granted = (
        select(DatabaseConnectionMemberAccess.id)
        .where(
            DatabaseConnectionMemberAccess.database_connection_id == DatabaseConnection.id,
            DatabaseConnectionMemberAccess.user_id == user.id,
        )
        .exists()
    )
    statement = select(DatabaseConnection.id).where(
        DatabaseConnection.workspace_id == workspace.id,
        DatabaseConnection.id.in_(candidate_ids),
        or_(DatabaseConnection.access_restricted.is_(False), granted),
    )
    return set(session.scalars(statement).all())


def set_connection_access_restricted(
    session: Session,
    connection: DatabaseConnection,
    *,
    access_restricted: bool,
) -> DatabaseConnection:
    """Set (or clear) the access restriction marker for a connection."""

    connection.access_restricted = access_restricted
    session.flush()
    return connection


def list_connection_member_grants(
    session: Session,
    connection: DatabaseConnection,
) -> list[DatabaseConnectionMemberAccess]:
    """Return the member access grants for a connection, oldest first."""

    statement = (
        select(DatabaseConnectionMemberAccess)
        .where(DatabaseConnectionMemberAccess.database_connection_id == connection.id)
        .order_by(DatabaseConnectionMemberAccess.created_at)
    )
    return list(session.scalars(statement).all())


def grant_connection_access(
    session: Session,
    *,
    workspace: Workspace,
    connection: DatabaseConnection,
    member_user_id: UUID,
) -> DatabaseConnectionMemberAccess:
    """Grant a workspace member access to a connection (idempotent).

    Raises ``ConnectionAccessMemberNotFoundError`` when the target user is not a
    member of the workspace. Owners/admins already have implicit access, so a
    grant for them is accepted but redundant.
    """

    if _get_workspace_membership(session, workspace, member_user_id) is None:
        raise ConnectionAccessMemberNotFoundError(
            "The target user is not a member of this workspace."
        )

    existing = session.scalars(
        select(DatabaseConnectionMemberAccess).where(
            DatabaseConnectionMemberAccess.database_connection_id == connection.id,
            DatabaseConnectionMemberAccess.user_id == member_user_id,
        )
    ).one_or_none()
    if existing is not None:
        return existing

    grant = DatabaseConnectionMemberAccess(
        workspace_id=workspace.id,
        database_connection_id=connection.id,
        user_id=member_user_id,
    )
    session.add(grant)
    session.flush()
    return grant


def revoke_connection_access(
    session: Session,
    *,
    connection: DatabaseConnection,
    member_user_id: UUID,
) -> None:
    """Revoke a member's access grant, raising when no grant exists."""

    grant = session.scalars(
        select(DatabaseConnectionMemberAccess).where(
            DatabaseConnectionMemberAccess.database_connection_id == connection.id,
            DatabaseConnectionMemberAccess.user_id == member_user_id,
        )
    ).one_or_none()
    if grant is None:
        raise ConnectionAccessGrantNotFoundError(
            "No access grant exists for this member."
        )
    session.delete(grant)
    session.flush()


def revoke_all_connection_access_for_member(
    session: Session,
    *,
    workspace_id: UUID,
    user_id: UUID,
) -> int:
    """Delete every connection access grant a user holds in a workspace.

    Called whenever a workspace membership goes away. A grant row outlives the
    membership otherwise, so re-inviting the same user would silently restore
    their access to restricted connections without an admin regranting it.
    Returns the number of grants removed, for audit metadata.
    """

    grants = list(
        session.scalars(
            select(DatabaseConnectionMemberAccess).where(
                DatabaseConnectionMemberAccess.workspace_id == workspace_id,
                DatabaseConnectionMemberAccess.user_id == user_id,
            )
        ).all()
    )
    for grant in grants:
        session.delete(grant)
    session.flush()
    return len(grants)


def delete_database_connection(
    session: Session,
    connection: DatabaseConnection,
) -> None:
    """Delete a database connection from a workspace."""

    from sql_assistant.platform.query.query_execution_service import evict_user_database_engines

    connection_id = connection.id
    session.delete(connection)
    session.flush()
    evict_user_database_engines(connection_id)


def decrypt_database_password(
    connection: DatabaseConnection,
    settings: Settings,
) -> str | None:
    """Decrypt the stored database password for runtime use."""

    if connection.encrypted_password is None:
        return None
    return decrypt_secret(connection.encrypted_password, settings)
