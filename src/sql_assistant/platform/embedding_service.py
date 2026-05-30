from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256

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


def create_embedding(settings: Settings, text: str) -> EmbeddingResult:
    """Create an embedding for text using the configured provider."""

    provider_type = settings.embedding_provider_type
    if not provider_type:
        raise EmbeddingProviderError("Embedding provider is not configured.")
    if provider_type == "fake":
        return create_fake_embedding(text, dimensions=settings.embedding_dimensions)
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
