from __future__ import annotations

from collections.abc import Generator

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.core.crypto import encrypt_secret
from sql_assistant.db.base import Base
from sql_assistant.platform.metadata.llm_provider_service import create_llm_provider_connection
from sql_assistant.platform.metadata.llm_provider_test_service import (
    build_llm_provider_test_request,
    check_llm_provider_connection,
)
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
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


def test_build_llm_provider_test_request_creates_openai_request(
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
        api_key="sk-test-secret",
    )

    request = build_llm_provider_test_request(connection, settings)

    assert request.url == "https://api.openai.com/v1/models"
    assert request.headers == {"Authorization": "Bearer sk-test-secret"}


def test_build_llm_provider_test_request_requires_openai_compatible_base_url(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = LLMProviderConnection(
        workspace=workspace,
        name="Local Compatible",
        provider_type=LLMProviderType.OPENAI_COMPATIBLE,
        encrypted_api_key=encrypt_secret("local-secret", settings),
    )
    session.add(connection)
    session.flush()

    with pytest.raises(ValueError, match="Base URL is required"):
        build_llm_provider_test_request(connection, settings)


def test_build_llm_provider_test_request_creates_groq_request(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Groq",
        provider_type=LLMProviderType.GROQ,
        api_key="gsk-test-secret",
    )

    request = build_llm_provider_test_request(connection, settings)

    assert request.url == "https://api.groq.com/openai/v1/models"
    assert request.headers == {"Authorization": "Bearer gsk-test-secret"}


def test_check_llm_provider_connection_returns_success_for_successful_response(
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
        api_key="sk-test-secret",
    )
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200)))

    result = check_llm_provider_connection(connection, settings, client)

    assert result.is_successful is True
    assert result.message == "LLM provider connection succeeded."


def test_check_llm_provider_connection_returns_failure_for_http_error(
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
        api_key="sk-test-secret",
    )
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(401)))

    result = check_llm_provider_connection(connection, settings, client)

    assert result.is_successful is False
    assert result.message == "LLM provider connection failed: HTTP 401"
