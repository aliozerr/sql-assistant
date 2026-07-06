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
    UnsupportedLLMProviderBaseURLError,
    create_llm_provider_connection,
    decrypt_llm_provider_api_key,
    get_llm_provider_connection_by_name,
    list_llm_provider_connections,
    normalize_connection_name,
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
