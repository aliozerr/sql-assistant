from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from sql_assistant.core.config import Settings
from sql_assistant.platform.metadata.llm_provider_service import (
    decrypt_llm_provider_api_key,
    normalize_provider_base_url,
)
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType

OPENAI_MODELS_URL = "https://api.openai.com/v1/models"
ANTHROPIC_MODELS_URL = "https://api.anthropic.com/v1/models"
GOOGLE_MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"


@dataclass(frozen=True)
class LLMProviderTestResult:
    """Result of a runtime LLM provider connection check."""

    is_successful: bool
    message: str


@dataclass(frozen=True)
class LLMProviderTestRequest:
    """HTTP request data for a runtime LLM provider connection check."""

    url: str
    headers: dict[str, str]


def build_llm_provider_test_request(
    connection: LLMProviderConnection,
    settings: Settings,
) -> LLMProviderTestRequest:
    """Build a provider-specific HTTP request for a lightweight health check."""

    api_key = decrypt_llm_provider_api_key(connection, settings)

    if connection.provider_type == LLMProviderType.OPENAI:
        return LLMProviderTestRequest(
            url=_join_models_url(connection.base_url or OPENAI_MODELS_URL),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    if connection.provider_type in (
        LLMProviderType.OPENAI_COMPATIBLE,
        LLMProviderType.LOCAL,
    ):
        base_url = normalize_provider_base_url(
            connection.provider_type,
            connection.base_url,
            settings,
        )
        if base_url is None:
            raise ValueError("Base URL is required for OpenAI-compatible and local providers.")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        return LLMProviderTestRequest(
            url=_join_models_url(base_url),
            headers=headers,
        )

    if connection.provider_type == LLMProviderType.ANTHROPIC:
        return LLMProviderTestRequest(
            url=_join_models_url(connection.base_url or ANTHROPIC_MODELS_URL),
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
        )

    if connection.provider_type == LLMProviderType.GOOGLE:
        base_url = _join_models_url(connection.base_url or GOOGLE_MODELS_URL)
        separator = "&" if "?" in base_url else "?"
        return LLMProviderTestRequest(
            url=f"{base_url}{separator}{urlencode({'key': api_key})}",
            headers={},
        )

    if connection.provider_type == LLMProviderType.GROQ:
        return LLMProviderTestRequest(
            url=_join_models_url(connection.base_url or GROQ_MODELS_URL),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    raise ValueError(f"Unsupported LLM provider: {connection.provider_type.value}")


def _join_models_url(base_url: str) -> str:
    """Return a provider models endpoint URL from a base URL or full models URL."""

    normalized_url = base_url.rstrip("/")
    if normalized_url.endswith("/models"):
        return normalized_url
    return f"{normalized_url}/models"


def check_llm_provider_connection(
    connection: LLMProviderConnection,
    settings: Settings,
    client: httpx.Client | None = None,
) -> LLMProviderTestResult:
    """Call a provider models endpoint and return a lightweight health result."""

    try:
        request = build_llm_provider_test_request(connection, settings)
    except ValueError as error:
        return LLMProviderTestResult(is_successful=False, message=str(error))

    owns_client = client is None
    http_client = client or httpx.Client(timeout=10)
    try:
        response = http_client.get(request.url, headers=request.headers)
    except httpx.RequestError as error:
        return LLMProviderTestResult(
            is_successful=False,
            message=f"LLM provider connection failed: {error.__class__.__name__}",
        )
    finally:
        if owns_client:
            http_client.close()

    if response.is_success:
        return LLMProviderTestResult(
            is_successful=True,
            message="LLM provider connection succeeded.",
        )

    return LLMProviderTestResult(
        is_successful=False,
        message=f"LLM provider connection failed: HTTP {response.status_code}",
    )
