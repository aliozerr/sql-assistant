from sql_assistant.platform.metadata.capabilities import (
    get_database_provider_capabilities,
    get_llm_provider_capabilities,
)
from sql_assistant.platform.models import DatabaseProviderType, LLMProviderType


def test_get_llm_provider_capabilities_returns_supported_provider_types() -> None:
    capabilities = get_llm_provider_capabilities()

    assert [capability.provider_type for capability in capabilities] == [
        LLMProviderType.OPENAI,
        LLMProviderType.ANTHROPIC,
        LLMProviderType.GOOGLE,
        LLMProviderType.GROQ,
        LLMProviderType.OPENAI_COMPATIBLE,
        LLMProviderType.LOCAL,
    ]
    groq = capabilities[3]
    assert groq.default_base_url == "https://api.groq.com/openai/v1"
    assert groq.default_model == "openai/gpt-oss-120b"

    local = capabilities[-1]
    assert local.provider_type is LLMProviderType.LOCAL
    assert local.requires_api_key is False
    assert local.supports_custom_base_url is True
    assert local.default_base_url == "http://localhost:11434/v1"
    assert any(field.key == "base_url" for field in local.fields)
    api_key_field = next(field for field in local.fields if field.key == "api_key")
    assert api_key_field.required is False


def test_get_database_provider_capabilities_marks_discovery_support() -> None:
    capabilities = get_database_provider_capabilities()

    support_by_provider = {
        capability.provider_type: (
            capability.supports_schema_discovery,
            capability.supports_routine_discovery,
        )
        for capability in capabilities
    }
    assert support_by_provider == {
        DatabaseProviderType.POSTGRESQL: (True, True),
        DatabaseProviderType.MYSQL: (True, True),
        DatabaseProviderType.SQLITE: (True, True),
    }
