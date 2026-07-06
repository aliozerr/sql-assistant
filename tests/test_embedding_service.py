from __future__ import annotations

from typing import Any, cast

import httpx
import pytest
from pydantic import ValidationError

from sql_assistant.core.config import Settings
from sql_assistant.platform.memory.embedding_service import (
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


def test_settings_rejects_unsupported_embedding_provider() -> None:
    with pytest.raises(ValidationError):
        Settings(embedding_provider_type=cast(Any, "unsupported"))


def test_create_embedding_uses_local_http_provider() -> None:
    settings = Settings(
        embedding_provider_type="local_http",
        embedding_base_url="http://embedding.local/v1",
        embedding_model="text-embedding-bge-m3",
        embedding_dimensions=4,
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "data": [
                    {
                        "embedding": [0.1, -0.2, 0.3, 0.4],
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = create_embedding(settings, "Question: revenue", client)

    assert result.provider_type == "local_http"
    assert result.model == "text-embedding-bge-m3"
    assert result.dimensions == 4
    assert result.embedding == [0.1, -0.2, 0.3, 0.4]
    assert requests[0].url == "http://embedding.local/v1/embeddings"
    assert requests[0].headers["content-type"] == "application/json"
    assert requests[0].read() == (
        b'{"model":"text-embedding-bge-m3","input":["Question: revenue"]}'
    )


def test_create_embedding_rejects_local_http_dimension_mismatch() -> None:
    settings = Settings(
        embedding_provider_type="local_http",
        embedding_base_url="http://embedding.local/v1",
        embedding_model="text-embedding-bge-m3",
        embedding_dimensions=4,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}]})
        )
    )

    with pytest.raises(EmbeddingProviderError, match="unexpected dimensions"):
        create_embedding(settings, "Question: revenue", client)


def test_create_embedding_rejects_boolean_embedding_values() -> None:
    settings = Settings(
        embedding_provider_type="local_http",
        embedding_base_url="http://embedding.local/v1",
        embedding_model="text-embedding-bge-m3",
        embedding_dimensions=4,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={"data": [{"embedding": [0.1, True, 0.3, 0.4]}]},
            )
        )
    )

    with pytest.raises(EmbeddingProviderError, match="non-numeric"):
        create_embedding(settings, "Question: revenue", client)


def test_create_embedding_normalizes_local_http_provider_errors() -> None:
    settings = Settings(
        embedding_provider_type="local_http",
        embedding_base_url="http://embedding.local/v1",
        embedding_model="text-embedding-bge-m3",
        embedding_dimensions=4,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(500, json={"secret": "nope"}))
    )

    with pytest.raises(EmbeddingProviderError, match="error response"):
        create_embedding(settings, "Question: revenue", client)


def test_create_embedding_uses_openai_compatible_provider() -> None:
    settings = Settings(
        embedding_provider_type="openai_compatible",
        embedding_api_key="embedding-secret",
        embedding_base_url="https://embedding.example/v1",
        embedding_model="text-embedding-3-small",
        embedding_dimensions=4,
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"data": [{"embedding": [0, 1, 2, 3]}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = create_embedding(settings, "Question: revenue", client)

    assert result.provider_type == "openai_compatible"
    assert result.model == "text-embedding-3-small"
    assert result.dimensions == 4
    assert result.embedding == [0.0, 1.0, 2.0, 3.0]
    assert requests[0].url == "https://embedding.example/v1/embeddings"
    assert requests[0].headers["authorization"] == "Bearer embedding-secret"
    assert requests[0].read() == (
        b'{"model":"text-embedding-3-small","input":["Question: revenue"]}'
    )


def test_create_embedding_requires_openai_compatible_api_key() -> None:
    settings = Settings(
        embedding_provider_type="openai_compatible",
        embedding_api_key=None,
        embedding_base_url="https://embedding.example/v1",
        embedding_model="text-embedding-3-small",
        embedding_dimensions=4,
    )

    with pytest.raises(EmbeddingProviderError, match="API key"):
        create_embedding(settings, "Question: revenue")


def test_create_embedding_requires_openai_compatible_base_url() -> None:
    settings = Settings(
        embedding_provider_type="openai_compatible",
        embedding_api_key="embedding-secret",
        embedding_base_url=None,
        embedding_model="text-embedding-3-small",
        embedding_dimensions=4,
    )

    with pytest.raises(EmbeddingProviderError, match="base URL"):
        create_embedding(settings, "Question: revenue")


def test_create_embedding_normalizes_openai_compatible_malformed_response() -> None:
    settings = Settings(
        embedding_provider_type="openai_compatible",
        embedding_api_key="embedding-secret",
        embedding_base_url="https://embedding.example/v1",
        embedding_model="text-embedding-3-small",
        embedding_dimensions=4,
    )
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, content=b"not-json"))
    )

    with pytest.raises(EmbeddingProviderError, match="not valid JSON"):
        create_embedding(settings, "Question: revenue", client)
