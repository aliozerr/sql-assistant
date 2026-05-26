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
    ]
    assert [provider["provider_type"] for provider in body["database_providers"]] == [
        "postgresql",
        "mysql",
        "sqlite",
        "mssql",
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


def test_provider_capabilities_marks_unsupported_mssql_discovery() -> None:
    client = TestClient(create_app())

    response = client.get("/capabilities/providers")

    assert response.status_code == 200
    mssql = next(
        provider
        for provider in response.json()["database_providers"]
        if provider["provider_type"] == "mssql"
    )
    assert mssql["supports_schema_discovery"] is False
    assert mssql["supports_routine_discovery"] is False
