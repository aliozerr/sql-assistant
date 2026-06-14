from fastapi.testclient import TestClient

from sql_assistant.api.app import create_app


def test_provider_capabilities_returns_supported_provider_options() -> None:
    client = TestClient(create_app())

    response = client.get("/capabilities/providers")

    assert response.status_code == 200
    body = response.json()
    assert [provider["provider_type"] for provider in body["llm_providers"]] == [
        "openai",
        "anthropic",
        "google",
        "groq",
        "openai_compatible",
        "local",
    ]
    local_provider = body["llm_providers"][-1]
    assert local_provider["requires_api_key"] is False
    assert local_provider["default_base_url"] == "http://localhost:11434/v1"
    assert [provider["provider_type"] for provider in body["database_providers"]] == [
        "postgresql",
        "mysql",
        "sqlite",
    ]
    assert body["llm_providers"][0]["fields"][0] == {
        "key": "api_key",
        "label": "API Key",
        "field_type": "password",
        "required": True,
        "secret": True,
        "default_value": None,
    }
    assert body["database_providers"][0]["default_port"] == 5432


def test_provider_capabilities_omits_unsupported_mssql() -> None:
    client = TestClient(create_app())

    response = client.get("/capabilities/providers")

    assert response.status_code == 200
    provider_types = {
        provider["provider_type"] for provider in response.json()["database_providers"]
    }
    assert "mssql" not in provider_types
