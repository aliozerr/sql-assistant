from __future__ import annotations

from ipaddress import ip_address
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.core.config import LOCAL_APP_ENVS, Settings
from sql_assistant.core.crypto import decrypt_secret, encrypt_secret
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType, Workspace


class DuplicateLLMProviderConnectionNameError(ValueError):
    """Raised when a provider connection name already exists in a workspace."""


class UnsupportedLLMProviderBaseURLError(ValueError):
    """Raised when a provider type is paired with an unsupported base URL."""


class LLMProviderCredentialReplacementRequiredError(ValueError):
    """Raised when an endpoint change would otherwise reuse an existing secret."""


def normalize_connection_name(name: str) -> str:
    """Normalize a user-facing connection name for storage."""

    return " ".join(name.strip().split())


def normalize_provider_base_url(
    provider_type: LLMProviderType,
    base_url: str | None,
    settings: Settings,
) -> str | None:
    """Normalize and validate a custom provider base URL for storage."""

    normalized_base_url = base_url.strip() if base_url else None
    if provider_type in (LLMProviderType.OPENAI_COMPATIBLE, LLMProviderType.LOCAL):
        if not normalized_base_url:
            raise UnsupportedLLMProviderBaseURLError(
                "Base URL is required for OpenAI-compatible and local providers."
            )
        _validate_custom_provider_url(normalized_base_url, settings)
        return normalized_base_url
    if normalized_base_url is not None:
        raise UnsupportedLLMProviderBaseURLError(
            "Base URL is only supported for OpenAI-compatible and local providers."
        )
    return None


def _validate_custom_provider_url(base_url: str, settings: Settings) -> None:
    """Reject unsafe custom provider endpoints for the current deployment."""

    parsed_url = urlsplit(base_url)
    if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
        raise UnsupportedLLMProviderBaseURLError(
            "Custom provider base URL must be an absolute HTTP or HTTPS URL."
        )
    if parsed_url.username is not None or parsed_url.password is not None:
        raise UnsupportedLLMProviderBaseURLError(
            "Custom provider base URL must not contain embedded credentials."
        )
    if parsed_url.query or parsed_url.fragment:
        raise UnsupportedLLMProviderBaseURLError(
            "Custom provider base URL must not contain a query string or fragment."
        )

    if settings.app_env.casefold() in LOCAL_APP_ENVS:
        return

    hostname = parsed_url.hostname.casefold()
    allowed_hosts = {host.strip().casefold() for host in settings.llm_provider_allowed_hosts}
    if hostname not in allowed_hosts:
        raise UnsupportedLLMProviderBaseURLError(
            "Custom provider hostname is not present in LLM_PROVIDER_ALLOWED_HOSTS."
        )

    private_target = _is_private_provider_host(hostname)
    if private_target and not settings.llm_provider_allow_private_networks:
        raise UnsupportedLLMProviderBaseURLError(
            "Private-network LLM provider URLs are disabled for this deployment."
        )
    if parsed_url.scheme != "https" and not (
        private_target and settings.llm_provider_allow_private_networks
    ):
        raise UnsupportedLLMProviderBaseURLError(
            "Production custom provider URLs must use HTTPS."
        )


def _is_private_provider_host(hostname: str) -> bool:
    """Return whether a hostname is an explicit local/private destination."""

    if hostname == "localhost" or hostname.endswith(
        (".localhost", ".local", ".internal", ".lan")
    ):
        return True
    try:
        return not ip_address(hostname).is_global
    except ValueError:
        return False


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
    normalized_base_url = normalize_provider_base_url(provider_type, base_url, settings)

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
    normalized_base_url = normalize_provider_base_url(provider_type, base_url, settings)
    endpoint_changed = (
        provider_type != connection.provider_type or normalized_base_url != connection.base_url
    )
    if endpoint_changed and api_key is None and provider_type != LLMProviderType.LOCAL:
        raise LLMProviderCredentialReplacementRequiredError(
            "A new API key is required when changing the provider type or base URL."
        )

    connection.name = normalized_name
    connection.provider_type = provider_type
    connection.base_url = normalized_base_url
    connection.default_model = default_model
    if api_key is not None:
        connection.encrypted_api_key = encrypt_secret(api_key, settings)
    elif endpoint_changed:
        # A local endpoint may be keyless, but it must never inherit a credential
        # that was encrypted for a different provider or host.
        connection.encrypted_api_key = encrypt_secret("", settings)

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
