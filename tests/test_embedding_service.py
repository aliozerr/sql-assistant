from __future__ import annotations

import pytest

from sql_assistant.core.config import Settings
from sql_assistant.platform.embedding_service import (
    EmbeddingProviderError,
    create_embedding,
)


def test_create_embedding_uses_fake_provider() -> None:
    settings = Settings(embedding_provider_type="fake", embedding_dimensions=4)

    result = create_embedding(settings, "Question: revenue")

    assert result.provider_type == "fake"
    assert result.model == "fake-deterministic"
    assert result.dimensions == 4
    assert len(result.embedding) == 4
    assert result.embedding == create_embedding(settings, "Question: revenue").embedding


def test_create_embedding_requires_provider_configuration() -> None:
    with pytest.raises(EmbeddingProviderError):
        create_embedding(Settings(embedding_provider_type=None), "Question: revenue")
