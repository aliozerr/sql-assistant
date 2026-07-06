from __future__ import annotations

from sql_assistant.platform.models import DatabaseProviderType, LLMProviderType
from sql_assistant.platform.schemas import (
    ConnectionFieldCapabilityResponse,
    DatabaseProviderCapabilityResponse,
    LLMProviderCapabilityResponse,
)


def get_llm_provider_capabilities() -> list[LLMProviderCapabilityResponse]:
    """Return LLM provider options that the API can currently store and test."""

    return [
        LLMProviderCapabilityResponse(
            provider_type=LLMProviderType.OPENAI,
            label="OpenAI",
            requires_api_key=True,
            supports_custom_base_url=False,
            default_base_url=None,
            default_model=None,
            fields=[
                ConnectionFieldCapabilityResponse(
                    key="api_key",
                    label="API Key",
                    field_type="password",
                    required=True,
                    secret=True,
                ),
                ConnectionFieldCapabilityResponse(
                    key="default_model",
                    label="Default Model",
                    field_type="text",
                    required=True,
                    secret=False,
                ),
            ],
        ),
        LLMProviderCapabilityResponse(
            provider_type=LLMProviderType.ANTHROPIC,
            label="Anthropic",
            requires_api_key=True,
            supports_custom_base_url=False,
            default_base_url=None,
            default_model=None,
            fields=[
                ConnectionFieldCapabilityResponse(
                    key="api_key",
                    label="API Key",
                    field_type="password",
                    required=True,
                    secret=True,
                ),
                ConnectionFieldCapabilityResponse(
                    key="default_model",
                    label="Default Model",
                    field_type="text",
                    required=True,
                    secret=False,
                ),
            ],
        ),
        LLMProviderCapabilityResponse(
            provider_type=LLMProviderType.GOOGLE,
            label="Google Gemini",
            requires_api_key=True,
            supports_custom_base_url=False,
            default_base_url=None,
            default_model=None,
            fields=[
                ConnectionFieldCapabilityResponse(
                    key="api_key",
                    label="API Key",
                    field_type="password",
                    required=True,
                    secret=True,
                ),
                ConnectionFieldCapabilityResponse(
                    key="default_model",
                    label="Default Model",
                    field_type="text",
                    required=True,
                    secret=False,
                ),
            ],
        ),
        LLMProviderCapabilityResponse(
            provider_type=LLMProviderType.GROQ,
            label="Groq",
            requires_api_key=True,
            supports_custom_base_url=False,
            default_base_url="https://api.groq.com/openai/v1",
            default_model="openai/gpt-oss-120b",
            fields=[
                ConnectionFieldCapabilityResponse(
                    key="api_key",
                    label="API Key",
                    field_type="password",
                    required=True,
                    secret=True,
                ),
                ConnectionFieldCapabilityResponse(
                    key="default_model",
                    label="Default Model",
                    field_type="text",
                    required=True,
                    secret=False,
                    default_value="openai/gpt-oss-120b",
                ),
            ],
        ),
        LLMProviderCapabilityResponse(
            provider_type=LLMProviderType.OPENAI_COMPATIBLE,
            label="OpenAI Compatible",
            requires_api_key=True,
            supports_custom_base_url=True,
            default_base_url=None,
            default_model=None,
            fields=[
                ConnectionFieldCapabilityResponse(
                    key="api_key",
                    label="API Key",
                    field_type="password",
                    required=True,
                    secret=True,
                ),
                ConnectionFieldCapabilityResponse(
                    key="base_url",
                    label="Base URL",
                    field_type="url",
                    required=True,
                    secret=False,
                ),
                ConnectionFieldCapabilityResponse(
                    key="default_model",
                    label="Default Model",
                    field_type="text",
                    required=True,
                    secret=False,
                ),
            ],
        ),
        LLMProviderCapabilityResponse(
            provider_type=LLMProviderType.LOCAL,
            label="Local model",
            requires_api_key=False,
            supports_custom_base_url=True,
            default_base_url="http://localhost:11434/v1",
            default_model=None,
            fields=[
                ConnectionFieldCapabilityResponse(
                    key="base_url",
                    label="Base URL",
                    field_type="url",
                    required=True,
                    secret=False,
                ),
                ConnectionFieldCapabilityResponse(
                    key="default_model",
                    label="Default Model",
                    field_type="text",
                    required=True,
                    secret=False,
                ),
                ConnectionFieldCapabilityResponse(
                    key="api_key",
                    label="API Key (optional)",
                    field_type="password",
                    required=False,
                    secret=True,
                ),
            ],
        ),
    ]


def get_database_provider_capabilities() -> list[DatabaseProviderCapabilityResponse]:
    """Return database provider options that the API can currently store and inspect."""

    shared_network_fields = [
        ConnectionFieldCapabilityResponse(
            key="host",
            label="Host",
            field_type="text",
            required=True,
            secret=False,
        ),
        ConnectionFieldCapabilityResponse(
            key="port",
            label="Port",
            field_type="number",
            required=False,
            secret=False,
        ),
        ConnectionFieldCapabilityResponse(
            key="database_name",
            label="Database Name",
            field_type="text",
            required=True,
            secret=False,
        ),
        ConnectionFieldCapabilityResponse(
            key="username",
            label="Username",
            field_type="text",
            required=True,
            secret=False,
        ),
        ConnectionFieldCapabilityResponse(
            key="password",
            label="Password",
            field_type="password",
            required=False,
            secret=True,
        ),
        ConnectionFieldCapabilityResponse(
            key="ssl_mode",
            label="SSL Mode",
            field_type="text",
            required=False,
            secret=False,
        ),
    ]

    return [
        DatabaseProviderCapabilityResponse(
            provider_type=DatabaseProviderType.POSTGRESQL,
            label="PostgreSQL",
            default_port=5432,
            supports_schema_discovery=True,
            supports_routine_discovery=True,
            fields=[
                field.model_copy(update={"default_value": "5432"})
                if field.key == "port"
                else field
                for field in shared_network_fields
            ],
        ),
        DatabaseProviderCapabilityResponse(
            provider_type=DatabaseProviderType.MYSQL,
            label="MySQL",
            default_port=3306,
            supports_schema_discovery=True,
            supports_routine_discovery=True,
            fields=[
                field.model_copy(update={"default_value": "3306"})
                if field.key == "port"
                else field
                for field in shared_network_fields
            ],
        ),
        DatabaseProviderCapabilityResponse(
            provider_type=DatabaseProviderType.SQLITE,
            label="SQLite",
            default_port=None,
            supports_schema_discovery=True,
            supports_routine_discovery=True,
            fields=[
                ConnectionFieldCapabilityResponse(
                    key="database_name",
                    label="Database File Path",
                    field_type="text",
                    required=True,
                    secret=False,
                ),
            ],
        ),
        # MSSQL is intentionally not offered: it has no SQLAlchemy URL/driver
        # mapping and no read-only session enforcement, so it cannot be queried
        # safely. Connection creation rejects it as well.
    ]
