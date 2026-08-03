from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

import httpx

from sql_assistant.core.config import Settings


class EmbeddingProviderError(RuntimeError):
    """Raised when an embedding provider cannot create an embedding."""


@dataclass(frozen=True)
class EmbeddingResult:
    """Embedding payload returned by a provider."""

    embedding: list[float]
    provider_type: str
    model: str
    dimensions: int


def embedding_provider_uses_network(settings: Settings) -> bool:
    """Return whether embedding text would leave the application process."""

    return settings.embedding_provider_type in {"local_http", "openai_compatible"}


def create_embedding(
    settings: Settings,
    text: str,
    client: httpx.Client | None = None,
) -> EmbeddingResult:
    """Create an embedding for text using the configured provider."""

    provider_type = settings.embedding_provider_type
    if not provider_type:
        raise EmbeddingProviderError("Embedding provider is not configured.")
    if provider_type == "fake":
        return create_fake_embedding(text, dimensions=settings.embedding_dimensions)
    if provider_type == "local_http":
        return create_local_http_embedding(settings, text, client=client)
    if provider_type == "openai_compatible":
        return create_openai_compatible_embedding(settings, text, client=client)
    raise EmbeddingProviderError("Embedding provider is not supported yet.")


def create_fake_embedding(text: str, *, dimensions: int) -> EmbeddingResult:
    """Create a deterministic local embedding for tests and smoke development."""

    if dimensions <= 0:
        raise EmbeddingProviderError("Embedding dimensions must be positive.")
    values: list[float] = []
    seed = sha256(text.encode("utf-8")).digest()
    while len(values) < dimensions:
        for byte in seed:
            values.append(round((byte / 255.0) * 2.0 - 1.0, 6))
            if len(values) == dimensions:
                break
        seed = sha256(seed).digest()
    return EmbeddingResult(
        embedding=values,
        provider_type="fake",
        model="fake-deterministic",
        dimensions=dimensions,
    )


def create_local_http_embedding(
    settings: Settings,
    text: str,
    client: httpx.Client | None = None,
) -> EmbeddingResult:
    """Create an embedding through a local OpenAI-compatible HTTP endpoint."""

    if not settings.embedding_base_url:
        raise EmbeddingProviderError("Embedding base URL is not configured.")
    return _create_openai_style_embedding(
        settings,
        text,
        provider_type="local_http",
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key,
        client=client,
    )


def create_openai_compatible_embedding(
    settings: Settings,
    text: str,
    client: httpx.Client | None = None,
) -> EmbeddingResult:
    """Create an embedding through a managed OpenAI-compatible endpoint."""

    if not settings.embedding_base_url:
        raise EmbeddingProviderError("Embedding base URL is not configured.")
    if not settings.embedding_api_key:
        raise EmbeddingProviderError("Embedding API key is not configured.")
    return _create_openai_style_embedding(
        settings,
        text,
        provider_type="openai_compatible",
        base_url=settings.embedding_base_url,
        api_key=settings.embedding_api_key,
        client=client,
    )


def _create_openai_style_embedding(
    settings: Settings,
    text: str,
    *,
    provider_type: str,
    base_url: str,
    api_key: str | None,
    client: httpx.Client | None,
) -> EmbeddingResult:
    if settings.embedding_dimensions <= 0:
        raise EmbeddingProviderError("Embedding dimensions must be positive.")

    owns_client = client is None
    http_client = client or httpx.Client(timeout=30.0)
    url = f"{base_url.rstrip('/')}/embeddings"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        response = http_client.post(
            url,
            headers=headers,
            json={"model": settings.embedding_model, "input": [text]},
        )
        response.raise_for_status()
        response_json = response.json()
    except httpx.HTTPStatusError as error:
        raise EmbeddingProviderError("Embedding provider returned an error response.") from error
    except httpx.HTTPError as error:
        raise EmbeddingProviderError("Embedding provider request failed.") from error
    except ValueError as error:
        raise EmbeddingProviderError("Embedding provider response was not valid JSON.") from error
    finally:
        if owns_client:
            http_client.close()

    embedding = _extract_openai_compatible_embedding(response_json)
    if len(embedding) != settings.embedding_dimensions:
        raise EmbeddingProviderError("Embedding provider returned unexpected dimensions.")
    return EmbeddingResult(
        embedding=embedding,
        provider_type=provider_type,
        model=settings.embedding_model,
        dimensions=len(embedding),
    )


def _extract_openai_compatible_embedding(response_json: object) -> list[float]:
    if not isinstance(response_json, dict):
        raise EmbeddingProviderError("Embedding provider response was not a JSON object.")
    data = response_json.get("data")
    if not isinstance(data, list) or not data:
        raise EmbeddingProviderError("Embedding provider response did not include data.")
    first_item = data[0]
    if not isinstance(first_item, dict):
        raise EmbeddingProviderError("Embedding provider response data was malformed.")
    raw_embedding = first_item.get("embedding")
    if not isinstance(raw_embedding, list) or not raw_embedding:
        raise EmbeddingProviderError("Embedding provider response did not include an embedding.")

    embedding: list[float] = []
    for value in raw_embedding:
        if isinstance(value, bool) or not isinstance(value, int | float):
            raise EmbeddingProviderError("Embedding provider returned a non-numeric value.")
        embedding.append(float(value))
    return embedding
