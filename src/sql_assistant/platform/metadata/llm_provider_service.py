from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.core.crypto import decrypt_secret, encrypt_secret
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType, Workspace


class DuplicateLLMProviderConnectionNameError(ValueError):
    """Raised when a provider connection name already exists in a workspace."""


class UnsupportedLLMProviderBaseURLError(ValueError):
    """Raised when a provider type is paired with an unsupported base URL."""


def normalize_connection_name(name: str) -> str:
    """Normalize a user-facing connection name for storage."""

    return " ".join(name.strip().split())


def normalize_provider_base_url(
    provider_type: LLMProviderType,
    base_url: str | None,
) -> str | None:
    """Normalize and validate a custom provider base URL for storage."""

    normalized_base_url = base_url.strip() if base_url else None
    if provider_type in (LLMProviderType.OPENAI_COMPATIBLE, LLMProviderType.LOCAL):
        if not normalized_base_url:
            raise UnsupportedLLMProviderBaseURLError(
                "Base URL is required for OpenAI-compatible and local providers."
            )
        return normalized_base_url
    if normalized_base_url is not None:
        raise UnsupportedLLMProviderBaseURLError(
            "Base URL is only supported for OpenAI-compatible and local providers."
        )
    return None


def get_llm_provider_connection_by_name(
    session: Session,
    workspace: Workspace,
    name: str,
) -> LLMProviderConnection | None:
    """Return a provider connection by workspace and normalized name."""

    normalized_name = normalize_connection_name(name)
    statement = select(LLMProviderConnection).where(
        LLMProviderConnection.workspace_id == workspace.id,
        LLMProviderConnection.name == normalized_name,
    )
    return session.scalars(statement).one_or_none()


def get_llm_provider_connection(
    session: Session,
    workspace: Workspace,
    llm_provider_connection_id: UUID,
) -> LLMProviderConnection | None:
    """Return an LLM provider connection by workspace and id."""

    statement = select(LLMProviderConnection).where(
        LLMProviderConnection.workspace_id == workspace.id,
        LLMProviderConnection.id == llm_provider_connection_id,
    )
    return session.scalars(statement).one_or_none()


def create_llm_provider_connection(
    session: Session,
    workspace: Workspace,
    settings: Settings,
    name: str,
    provider_type: LLMProviderType,
    api_key: str | None = None,
    base_url: str | None = None,
    default_model: str | None = None,
) -> LLMProviderConnection:
    """Create an encrypted LLM provider connection in a workspace.

    ``api_key`` may be omitted for local model servers that need no key; an empty
    secret is stored so the runtime simply sends no Authorization header.
    """

    normalized_name = normalize_connection_name(name)
    if get_llm_provider_connection_by_name(session, workspace, normalized_name) is not None:
        raise DuplicateLLMProviderConnectionNameError(
            "An LLM provider connection with this name already exists."
        )
    normalized_base_url = normalize_provider_base_url(provider_type, base_url)

    connection = LLMProviderConnection(
        workspace=workspace,
        name=normalized_name,
        provider_type=provider_type,
        encrypted_api_key=encrypt_secret(api_key or "", settings),
        base_url=normalized_base_url,
        default_model=default_model,
    )
    session.add(connection)
    session.flush()
    return connection


def update_llm_provider_connection(
    session: Session,
    connection: LLMProviderConnection,
    workspace: Workspace,
    settings: Settings,
    name: str,
    provider_type: LLMProviderType,
    api_key: str | None = None,
    base_url: str | None = None,
    default_model: str | None = None,
) -> LLMProviderConnection:
    """Update an encrypted LLM provider connection in a workspace."""

    normalized_name = normalize_connection_name(name)
    existing_connection = get_llm_provider_connection_by_name(session, workspace, normalized_name)
    if existing_connection is not None and existing_connection.id != connection.id:
        raise DuplicateLLMProviderConnectionNameError(
            "An LLM provider connection with this name already exists."
        )
    normalized_base_url = normalize_provider_base_url(provider_type, base_url)

    connection.name = normalized_name
    connection.provider_type = provider_type
    connection.base_url = normalized_base_url
    connection.default_model = default_model
    if api_key is not None:
        connection.encrypted_api_key = encrypt_secret(api_key, settings)

    session.flush()
    return connection


def list_llm_provider_connections(
    session: Session,
    workspace: Workspace,
) -> list[LLMProviderConnection]:
    """Return active LLM provider connections for a workspace."""

    statement = (
        select(LLMProviderConnection)
        .where(
            LLMProviderConnection.workspace_id == workspace.id,
            LLMProviderConnection.is_active.is_(True),
        )
        .order_by(LLMProviderConnection.created_at)
    )
    return list(session.scalars(statement).all())


def delete_llm_provider_connection(
    session: Session,
    connection: LLMProviderConnection,
) -> None:
    """Delete an LLM provider connection from a workspace."""

    session.delete(connection)
    session.flush()


def decrypt_llm_provider_api_key(
    connection: LLMProviderConnection,
    settings: Settings,
) -> str:
    """Decrypt the stored API key for provider runtime use."""

    return decrypt_secret(connection.encrypted_api_key, settings)
