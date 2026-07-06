from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from sql_assistant.core.config import Settings
from sql_assistant.core.crypto import SecretDecryptionError
from sql_assistant.platform.metadata.database_connection_service import decrypt_database_password
from sql_assistant.platform.models import DatabaseConnection, DatabaseProviderType


@dataclass(frozen=True)
class DatabaseConnectionTestResult:
    """Result of a runtime database connection check."""

    is_successful: bool
    message: str


def build_sqlalchemy_url(connection: DatabaseConnection, settings: Settings) -> URL:
    """Build a SQLAlchemy URL for a stored database connection."""

    password = decrypt_database_password(connection, settings)

    if connection.provider_type == DatabaseProviderType.POSTGRESQL:
        return URL.create(
            "postgresql+psycopg",
            username=connection.username,
            password=password,
            host=connection.host,
            port=connection.port,
            database=connection.database_name,
        )

    if connection.provider_type == DatabaseProviderType.MYSQL:
        return URL.create(
            "mysql+pymysql",
            username=connection.username,
            password=password,
            host=connection.host,
            port=connection.port,
            database=connection.database_name,
        )

    if connection.provider_type == DatabaseProviderType.SQLITE:
        return URL.create("sqlite", database=connection.database_name)

    raise ValueError(f"Unsupported database provider: {connection.provider_type.value}")


def check_database_connection(
    connection: DatabaseConnection,
    settings: Settings,
) -> DatabaseConnectionTestResult:
    """Open a target database connection and run a lightweight health query."""

    try:
        url = build_sqlalchemy_url(connection, settings)
    except SecretDecryptionError:
        return DatabaseConnectionTestResult(
            is_successful=False,
            message="Stored database password could not be decrypted.",
        )
    except ValueError as error:
        return DatabaseConnectionTestResult(is_successful=False, message=str(error))

    engine: Engine | None = None
    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as target_connection:
            target_connection.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        return DatabaseConnectionTestResult(
            is_successful=False,
            message=f"Database connection failed: {error.__class__.__name__}",
        )
    finally:
        if engine is not None:
            engine.dispose()

    return DatabaseConnectionTestResult(
        is_successful=True,
        message="Database connection succeeded.",
    )
