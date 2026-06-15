from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.core.crypto import decrypt_secret, encrypt_secret
from sql_assistant.platform.models import DatabaseConnection, DatabaseProviderType, Workspace


class DuplicateDatabaseConnectionNameError(ValueError):
    """Raised when a database connection name already exists in a workspace."""


class UnsupportedDatabaseProviderError(ValueError):
    """Raised when a database provider cannot be used for connections."""


# Providers that have a SQLAlchemy URL/driver mapping and a read-only session
# configuration in query_execution_service. MSSQL is intentionally excluded.
SUPPORTED_DATABASE_PROVIDERS = frozenset(
    {
        DatabaseProviderType.POSTGRESQL,
        DatabaseProviderType.MYSQL,
        DatabaseProviderType.SQLITE,
    }
)


def _ensure_supported_provider(provider_type: DatabaseProviderType) -> None:
    if provider_type not in SUPPORTED_DATABASE_PROVIDERS:
        raise UnsupportedDatabaseProviderError(
            f"Database provider '{provider_type.value}' is not supported."
        )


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
    from sql_assistant.platform.query_execution_service import evict_user_database_engines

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


def delete_database_connection(
    session: Session,
    connection: DatabaseConnection,
) -> None:
    """Delete a database connection from a workspace."""

    from sql_assistant.platform.query_execution_service import evict_user_database_engines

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
