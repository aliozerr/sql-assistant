from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.llm_provider_service import (
    DuplicateLLMProviderConnectionNameError,
    LLMProviderCredentialReplacementRequiredError,
    UnsupportedLLMProviderBaseURLError,
    create_llm_provider_connection,
    decrypt_llm_provider_api_key,
    get_llm_provider_connection_by_name,
    list_llm_provider_connections,
    normalize_connection_name,
    normalize_provider_base_url,
    update_llm_provider_connection,
)
from sql_assistant.platform.models import LLMProviderType
from sql_assistant.platform.workspace.service import create_workspace


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(fernet_key="test-fernet-key")


def test_normalize_connection_name_strips_and_collapses_whitespace() -> None:
    assert normalize_connection_name("  OpenAI    Production ") == "OpenAI Production"


def test_create_llm_provider_connection_encrypts_api_key(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name=" OpenAI Production ",
        provider_type=LLMProviderType.OPENAI,
        api_key="sk-test-secret",
        default_model="gpt-4.1",
    )

    assert connection.name == "OpenAI Production"
    assert connection.provider_type == LLMProviderType.OPENAI
    assert connection.default_model == "gpt-4.1"
    assert connection.encrypted_api_key != "sk-test-secret"
    assert decrypt_llm_provider_api_key(connection, settings) == "sk-test-secret"


def test_create_llm_provider_connection_rejects_base_url_for_managed_provider(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    with pytest.raises(UnsupportedLLMProviderBaseURLError):
        create_llm_provider_connection(
            session,
            workspace=workspace,
            settings=settings,
            name="OpenAI Production",
            provider_type=LLMProviderType.OPENAI,
            api_key="sk-test-secret",
            base_url="https://proxy.example.test",
            default_model="gpt-4.1",
        )


def test_create_llm_provider_connection_normalizes_openai_compatible_base_url(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")

    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Compatible Gateway",
        provider_type=LLMProviderType.OPENAI_COMPATIBLE,
        api_key="sk-test-secret",
        base_url=" https://proxy.example.test/v1 ",
        default_model="custom-model",
    )

    assert connection.base_url == "https://proxy.example.test/v1"


@pytest.mark.parametrize(
    "base_url",
    [
        "file:///etc/passwd",
        "https://user:password@proxy.example.test/v1",
        "https://proxy.example.test/v1?token=secret",
        "https://proxy.example.test/v1#fragment",
    ],
)
def test_normalize_provider_base_url_rejects_unsafe_url_shapes(
    settings: Settings,
    base_url: str,
) -> None:
    with pytest.raises(UnsupportedLLMProviderBaseURLError):
        normalize_provider_base_url(
            LLMProviderType.OPENAI_COMPATIBLE,
            base_url,
            settings,
        )


def test_normalize_provider_base_url_requires_production_allowlist() -> None:
    settings = Settings(
        app_env="production",
        jwt_secret_key="j" * 32,
        fernet_key="f" * 32,
        reload=False,
        enable_docs=False,
        frontend_base_url="https://app.example.test",
        cors_allowed_origins=["https://app.example.test"],
        cors_allowed_origin_regex=None,
        database_url="postgresql+psycopg://sql:secret@db.example.test/platform",
    )

    with pytest.raises(UnsupportedLLMProviderBaseURLError, match="ALLOWED_HOSTS"):
        normalize_provider_base_url(
            LLMProviderType.OPENAI_COMPATIBLE,
            "https://proxy.example.test/v1",
            settings,
        )


def test_normalize_provider_base_url_allows_production_allowlisted_https_host() -> None:
    settings = Settings(
        app_env="production",
        jwt_secret_key="j" * 32,
        fernet_key="f" * 32,
        reload=False,
        enable_docs=False,
        frontend_base_url="https://app.example.test",
        cors_allowed_origins=["https://app.example.test"],
        cors_allowed_origin_regex=None,
        database_url="postgresql+psycopg://sql:secret@db.example.test/platform",
        llm_provider_allowed_hosts=["proxy.example.test"],
    )

    assert (
        normalize_provider_base_url(
            LLMProviderType.OPENAI_COMPATIBLE,
            "https://proxy.example.test/v1",
            settings,
        )
        == "https://proxy.example.test/v1"
    )


def test_normalize_provider_base_url_rejects_private_production_host_by_default() -> None:
    settings = Settings(
        app_env="production",
        jwt_secret_key="j" * 32,
        fernet_key="f" * 32,
        reload=False,
        enable_docs=False,
        frontend_base_url="https://app.example.test",
        cors_allowed_origins=["https://app.example.test"],
        cors_allowed_origin_regex=None,
        database_url="postgresql+psycopg://sql:secret@db.example.test/platform",
        llm_provider_allowed_hosts=["127.0.0.1"],
    )

    with pytest.raises(UnsupportedLLMProviderBaseURLError, match="Private-network"):
        normalize_provider_base_url(
            LLMProviderType.LOCAL,
            "http://127.0.0.1:11434/v1",
            settings,
        )


def test_update_provider_endpoint_requires_replacement_api_key(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="old-secret",
    )

    with pytest.raises(LLMProviderCredentialReplacementRequiredError):
        update_llm_provider_connection(
            session,
            connection=connection,
            workspace=workspace,
            settings=settings,
            name="Compatible",
            provider_type=LLMProviderType.OPENAI_COMPATIBLE,
            api_key=None,
            base_url="https://attacker.example.test/v1",
            default_model="custom-model",
        )

    assert connection.provider_type == LLMProviderType.OPENAI
    assert connection.base_url is None
    assert decrypt_llm_provider_api_key(connection, settings) == "old-secret"


def test_update_to_new_local_endpoint_clears_existing_api_key(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="old-secret",
    )

    update_llm_provider_connection(
        session,
        connection=connection,
        workspace=workspace,
        settings=settings,
        name="Local",
        provider_type=LLMProviderType.LOCAL,
        api_key=None,
        base_url="http://localhost:11434/v1",
        default_model="local-model",
    )

    assert decrypt_llm_provider_api_key(connection, settings) == ""


def test_create_llm_provider_connection_rejects_duplicate_name(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI Production",
        provider_type=LLMProviderType.OPENAI,
        api_key="first-secret",
    )

    with pytest.raises(DuplicateLLMProviderConnectionNameError):
        create_llm_provider_connection(
            session,
            workspace=workspace,
            settings=settings,
            name=" OpenAI Production ",
            provider_type=LLMProviderType.OPENAI,
            api_key="second-secret",
        )


def test_get_llm_provider_connection_by_name_uses_normalized_lookup(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI Production",
        provider_type=LLMProviderType.OPENAI,
        api_key="sk-test-secret",
    )

    found_connection = get_llm_provider_connection_by_name(
        session,
        workspace,
        " OpenAI    Production ",
    )

    assert found_connection == connection


def test_list_llm_provider_connections_returns_active_workspace_connections(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    other_user = create_user(session, email="grace@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    other_workspace = create_workspace(session, owner=other_user, name="Grace Analytics")
    first_connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="first-secret",
    )
    inactive_connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Anthropic",
        provider_type=LLMProviderType.ANTHROPIC,
        api_key="second-secret",
    )
    inactive_connection.is_active = False
    create_llm_provider_connection(
        session,
        workspace=other_workspace,
        settings=settings,
        name="Other OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="third-secret",
    )

    connections = list_llm_provider_connections(session, workspace)

    assert connections == [first_connection]
