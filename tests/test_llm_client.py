from __future__ import annotations

from collections.abc import Generator

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from sql_assistant.auth.service import create_user
from sql_assistant.core.config import Settings
from sql_assistant.db.base import Base
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.providers import LLMChatRequest, LLMMessage
from sql_assistant.platform.metadata.llm_provider_service import create_llm_provider_connection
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
    return Settings(
        fernet_key="test-fernet-key",
        openai_compatible_json_mode_enabled=False,
    )


def test_send_chat_request_posts_openai_payload_and_extracts_content(
    session: Session,
    settings: Settings,
) -> None:
    seen_request: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_request["url"] = str(request.url)
        seen_request["authorization"] = request.headers["authorization"]
        seen_request["body"] = request.read().decode("utf-8")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "SELECT 1"}}],
                "usage": {
                    "prompt_tokens": 12,
                    "completion_tokens": 4,
                    "total_tokens": 16,
                },
            },
        )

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
    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="gpt-4.1",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.content == "SELECT 1"
    assert result.usage is not None
    assert result.usage.input_tokens == 12
    assert result.usage.output_tokens == 4
    assert result.usage.total_tokens == 16
    assert seen_request["url"] == "https://api.openai.com/v1/chat/completions"
    assert seen_request["authorization"] == "Bearer sk-test-secret"
    assert '"model":"gpt-4.1"' in str(seen_request["body"])


def test_send_chat_request_revalidates_legacy_custom_provider_url(
    session: Session,
) -> None:
    local_settings = Settings(fernet_key="f" * 32)
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=local_settings,
        name="Compatible",
        provider_type=LLMProviderType.OPENAI_COMPATIBLE,
        api_key="sk-test-secret",
        base_url="https://proxy.example.test/v1",
        default_model="custom-model",
    )
    production_settings = Settings(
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

    with pytest.raises(LLMClientError, match="LLM_PROVIDER_ALLOWED_HOSTS"):
        send_chat_request(
            connection,
            production_settings,
            LLMChatRequest(
                model="custom-model",
                messages=[LLMMessage(role="user", content="Write SQL")],
            ),
        )


def test_send_chat_request_derives_openai_total_tokens_when_missing(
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
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "SELECT 1"}}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 4},
                },
            )
        )
    )

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="gpt-4.1",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.usage is not None
    assert result.usage.input_tokens == 12
    assert result.usage.output_tokens == 4
    assert result.usage.total_tokens == 16


def test_send_chat_request_uses_connection_default_model(
    session: Session,
    settings: Settings,
) -> None:
    seen_request: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_request["body"] = request.read().decode("utf-8")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "SELECT 1"}}]},
        )

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="sk-test-secret",
        default_model="gpt-default",
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.content == "SELECT 1"
    assert result.usage is None
    assert '"model":"gpt-default"' in str(seen_request["body"])


def test_send_chat_request_applies_request_timeout(
    session: Session,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_client: dict[str, object] = {}

    class FakeHTTPResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"choices": [{"message": {"content": "SELECT 1"}}]}

    class FakeHTTPClient:
        def __init__(self, *, timeout: object) -> None:
            seen_client["timeout"] = timeout

        def post(
            self,
            _url: str,
            *,
            headers: dict[str, str],
            json: dict[str, object],
        ) -> FakeHTTPResponse:
            seen_client["authorization"] = headers["Authorization"]
            seen_client["body"] = json
            return FakeHTTPResponse()

        def close(self) -> None:
            seen_client["closed"] = True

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
    monkeypatch.setattr("sql_assistant.llm.client.httpx.Client", FakeHTTPClient)

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="gpt-4.1",
            messages=[LLMMessage(role="user", content="Write SQL")],
            timeout_seconds=40.0,
        ),
    )

    assert result.content == "SELECT 1"
    # The read budget is the request timeout; the connect timeout is capped short
    # and separate so a hung provider fails fast.
    timeout = seen_client["timeout"]
    assert isinstance(timeout, httpx.Timeout)
    assert timeout.read == 40.0
    assert timeout.connect == settings.llm_connect_timeout_seconds
    assert seen_client["closed"] is True


def test_send_chat_request_extracts_anthropic_content(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Anthropic",
        provider_type=LLMProviderType.ANTHROPIC,
        api_key="anthropic-secret",
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "content": [{"text": "SELECT 2"}],
                    "usage": {"input_tokens": 20, "output_tokens": 5},
                },
            )
        )
    )

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="claude-sonnet-4-5",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.content == "SELECT 2"
    assert result.usage is not None
    assert result.usage.input_tokens == 20
    assert result.usage.output_tokens == 5
    assert result.usage.total_tokens == 25


def test_send_chat_request_extracts_google_content(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Google",
        provider_type=LLMProviderType.GOOGLE,
        api_key="google-secret",
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": "SELECT 3"}]}},
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 30,
                        "candidatesTokenCount": 6,
                        "totalTokenCount": 36,
                    },
                },
            )
        )
    )

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="gemini-2.5-pro",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.content == "SELECT 3"
    assert result.usage is not None
    assert result.usage.input_tokens == 30
    assert result.usage.output_tokens == 6
    assert result.usage.total_tokens == 36


def test_send_chat_request_derives_google_total_tokens_when_missing(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Google",
        provider_type=LLMProviderType.GOOGLE,
        api_key="google-secret",
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "candidates": [
                        {"content": {"parts": [{"text": "SELECT 3"}]}},
                    ],
                    "usageMetadata": {
                        "promptTokenCount": 30,
                        "candidatesTokenCount": 6,
                    },
                },
            )
        )
    )

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="gemini-2.5-pro",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.usage is not None
    assert result.usage.input_tokens == 30
    assert result.usage.output_tokens == 6
    assert result.usage.total_tokens == 36


def test_send_chat_request_posts_groq_payload_to_groq_base_url(
    session: Session,
    settings: Settings,
) -> None:
    seen_request: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_request["url"] = str(request.url)
        seen_request["authorization"] = request.headers["authorization"]
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "SELECT 4"}}],
                "usage": {
                    "prompt_tokens": 44,
                    "completion_tokens": 8,
                    "total_tokens": 52,
                },
            },
        )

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
    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="openai/gpt-oss-120b",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.content == "SELECT 4"
    assert result.usage is not None
    assert result.usage.input_tokens == 44
    assert result.usage.output_tokens == 8
    assert result.usage.total_tokens == 52
    assert seen_request["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen_request["authorization"] == "Bearer gsk-test-secret"


def test_send_chat_request_strips_openai_compatible_json_mode_by_default(
    session: Session,
    settings: Settings,
) -> None:
    seen_request: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_request["body"] = request.read().decode("utf-8")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"sql":"SELECT 1"}'}}]},
        )

    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="DeepSeek",
        provider_type=LLMProviderType.OPENAI_COMPATIBLE,
        api_key="sk-test-secret",
        base_url="https://api.deepseek.example/v1",
        default_model="deepseek-chat",
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="",
            messages=[LLMMessage(role="user", content="Write SQL")],
            response_format="json",
        ),
        client,
    )

    assert result.content == '{"sql":"SELECT 1"}'
    assert "response_format" not in str(seen_request["body"])


def test_send_chat_request_can_keep_openai_compatible_json_mode_when_enabled(
    session: Session,
) -> None:
    seen_request: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen_request["body"] = request.read().decode("utf-8")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"sql":"SELECT 1"}'}}]},
        )

    settings = Settings(
        fernet_key="test-fernet-key",
        openai_compatible_json_mode_enabled=True,
    )
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Compatible",
        provider_type=LLMProviderType.OPENAI_COMPATIBLE,
        api_key="sk-test-secret",
        base_url="https://api.compatible.example/v1",
        default_model="compatible-model",
    )
    client = httpx.Client(transport=httpx.MockTransport(handler))

    send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="",
            messages=[LLMMessage(role="user", content="Write SQL")],
            response_format="json",
        ),
        client,
    )

    assert '"response_format":{"type":"json_object"}' in str(seen_request["body"])


def test_send_chat_request_extracts_openai_compatible_content_parts(
    session: Session,
    settings: Settings,
) -> None:
    user = create_user(session, email="ada@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Ada Analytics")
    connection = create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Compatible",
        provider_type=LLMProviderType.OPENAI_COMPATIBLE,
        api_key="sk-test-secret",
        base_url="https://api.compatible.example/v1",
        default_model="compatible-model",
    )
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": [
                                    {"type": "text", "text": '{"sql":"SELECT 1"}'}
                                ]
                            }
                        }
                    ]
                },
            )
        )
    )

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.content == '{"sql":"SELECT 1"}'


def test_send_chat_request_ignores_invalid_usage_values(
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
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "SELECT 1"}}],
                    "usage": {
                        "prompt_tokens": True,
                        "completion_tokens": -1,
                        "total_tokens": "unknown",
                    },
                },
            )
        )
    )

    result = send_chat_request(
        connection,
        settings,
        LLMChatRequest(
            model="gpt-4.1",
            messages=[LLMMessage(role="user", content="Write SQL")],
        ),
        client,
    )

    assert result.content == "SELECT 1"
    assert result.usage is None


def test_send_chat_request_raises_for_http_error(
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

    with pytest.raises(LLMClientError, match="HTTP 401"):
        send_chat_request(
            connection,
            settings,
            LLMChatRequest(
                model="gpt-4.1",
                messages=[LLMMessage(role="user", content="Write SQL")],
            ),
            client,
        )


def test_send_chat_request_raises_for_non_json_response(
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
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, content=b"not-json"),
        )
    )

    with pytest.raises(LLMClientError, match="not valid JSON"):
        send_chat_request(
            connection,
            settings,
            LLMChatRequest(
                model="gpt-4.1",
                messages=[LLMMessage(role="user", content="Write SQL")],
            ),
            client,
        )


def test_send_chat_request_raises_for_non_object_json_response(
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
    client = httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json=[]))
    )

    with pytest.raises(LLMClientError, match="JSON object"):
        send_chat_request(
            connection,
            settings,
            LLMChatRequest(
                model="gpt-4.1",
                messages=[LLMMessage(role="user", content="Write SQL")],
            ),
            client,
        )


def _openai_connection(session: Session, settings: Settings) -> object:
    user = create_user(session, email="retry@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Retry Co")
    return create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="OpenAI",
        provider_type=LLMProviderType.OPENAI,
        api_key="sk-test-secret",
    )


def _chat_request() -> LLMChatRequest:
    return LLMChatRequest(model="gpt-4.1", messages=[LLMMessage(role="user", content="Write SQL")])


def test_retries_transient_connect_error_then_succeeds(session: Session) -> None:
    settings = Settings(
        fernet_key="test-fernet-key", llm_request_max_retries=2, llm_retry_backoff_seconds=0.0
    )
    connection = _openai_connection(session, settings)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("connection refused", request=request)
        return httpx.Response(200, json={"choices": [{"message": {"content": "SELECT 1"}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = send_chat_request(connection, settings, _chat_request(), client)

    assert result.content == "SELECT 1"
    assert calls["n"] == 2  # failed once, succeeded on the retry


def test_retries_exhausted_surface_the_connect_error(session: Session) -> None:
    settings = Settings(
        fernet_key="test-fernet-key", llm_request_max_retries=1, llm_retry_backoff_seconds=0.0
    )
    connection = _openai_connection(session, settings)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        raise httpx.ConnectError("connection refused", request=request)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(LLMClientError) as excinfo:
        send_chat_request(connection, settings, _chat_request(), client)

    assert "ConnectError" in str(excinfo.value)
    assert calls["n"] == 2  # initial attempt + one retry


def test_retries_retryable_status_then_succeeds(session: Session) -> None:
    settings = Settings(
        fernet_key="test-fernet-key", llm_request_max_retries=2, llm_retry_backoff_seconds=0.0
    )
    connection = _openai_connection(session, settings)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, json={"error": "unavailable"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "SELECT 1"}}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    result = send_chat_request(connection, settings, _chat_request(), client)

    assert result.content == "SELECT 1"
    assert calls["n"] == 2


def test_does_not_retry_non_retryable_status(session: Session) -> None:
    settings = Settings(
        fernet_key="test-fernet-key", llm_request_max_retries=2, llm_retry_backoff_seconds=0.0
    )
    connection = _openai_connection(session, settings)
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(401, json={"error": "unauthorized"})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    with pytest.raises(LLMClientError) as excinfo:
        send_chat_request(connection, settings, _chat_request(), client)

    assert "HTTP 401" in str(excinfo.value)
    assert calls["n"] == 1  # auth failure is not retried
