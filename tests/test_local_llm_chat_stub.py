"""End-to-end coverage for `local` LLM connections against a real stub server.

A standard OpenAI-compatible local server (Ollama / LM Studio / llama.cpp) is
emulated with a threaded ``http.server`` bound to an ephemeral port, and BOTH
provider paths are driven against the same running server over a real socket:

* the connection test (`check_llm_provider_connection`, a `GET /v1/models` ping)
* the chat path (`send_chat_request`, a `POST /v1/chat/completions` generation)

This proves the two paths agree end-to-end for `local` providers, that quirky
but valid local responses (missing ``usage``, alternate ``finish_reason``) parse,
that a genuinely malformed response surfaces a clear error, and — the regression
this fix targets — that slow local generation which overruns a cloud-tuned
timeout succeeds once given the larger local read budget.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Generator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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
from sql_assistant.platform.metadata.llm_provider_test_service import (
    check_llm_provider_connection,
)
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.platform.workspace.service import create_workspace

# A responder maps the parsed chat-completions request body to (status, body).
ChatResponder = Callable[[dict[str, object]], tuple[int, dict[str, object]]]


def _standard_chat_response(_body: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Return a well-formed OpenAI-compatible completion with token usage."""

    return 200, {
        "id": "chatcmpl-local-1",
        "object": "chat.completion",
        "model": "local-model",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": '{"sql":"SELECT 1","confidence":0.9,"explanation":"ok"}',
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18},
    }


class _LocalServerState:
    """Mutable configuration shared with the running stub server."""

    def __init__(self) -> None:
        self.base_url = ""
        self.chat_responder: ChatResponder = _standard_chat_response
        self.chat_delay_seconds = 0.0
        self.chat_requests: list[dict[str, object]] = []
        self.models_requests: list[str] = []


def _make_handler(state: _LocalServerState) -> type[BaseHTTPRequestHandler]:
    """Build a request handler class bound to the given server state."""

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:  # noqa: A002
            return None

        def _send_json(self, status: int, payload: dict[str, object]) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path.rstrip("/").endswith("/models"):
                state.models_requests.append(self.path)
                self._send_json(
                    200,
                    {"object": "list", "data": [{"id": "local-model", "object": "model"}]},
                )
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            body = json.loads(raw or b"{}")
            state.chat_requests.append(
                {
                    "path": self.path,
                    "body": body,
                    "authorization": self.headers.get("Authorization"),
                }
            )
            if self.path.rstrip("/").endswith("/chat/completions"):
                if state.chat_delay_seconds:
                    time.sleep(state.chat_delay_seconds)
                status, payload = state.chat_responder(body)
                self._send_json(status, payload)
                return
            self._send_json(404, {"error": "not found"})

    return Handler


@pytest.fixture
def local_server() -> Generator[_LocalServerState]:
    """Run a stub OpenAI-compatible local server on an ephemeral port."""

    state = _LocalServerState()
    server = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(state))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    state.base_url = f"http://{host}:{port}/v1"
    try:
        yield state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    with session_factory() as db_session:
        yield db_session


@pytest.fixture
def settings() -> Settings:
    return Settings(fernet_key="test-fernet-key", llm_retry_backoff_seconds=0.0)


def _local_connection(
    session: Session,
    settings: Settings,
    base_url: str,
) -> LLMProviderConnection:
    """Create a keyless `local` provider connection pointing at the stub server."""

    user = create_user(session, email="local@example.com", password="Correct-password1!")
    workspace = create_workspace(session, owner=user, name="Local Analytics")
    return create_llm_provider_connection(
        session,
        workspace=workspace,
        settings=settings,
        name="Local LM Studio",
        provider_type=LLMProviderType.LOCAL,
        base_url=base_url,
        default_model="local-model",
    )


def _chat_request(timeout_seconds: float | None = 5.0) -> LLMChatRequest:
    return LLMChatRequest(
        model="",
        messages=[LLMMessage(role="user", content="Write SQL")],
        temperature=0,
        max_tokens=3000,
        timeout_seconds=timeout_seconds,
        seed=7,
        top_p=1.0,
    )


def test_local_server_passes_connection_test_and_chat_path(
    local_server: _LocalServerState,
    session: Session,
    settings: Settings,
) -> None:
    connection = _local_connection(session, settings, local_server.base_url)

    test_result = check_llm_provider_connection(connection, settings)
    chat_result = send_chat_request(connection, settings, _chat_request())

    # The lightweight GET /models test and the POST /chat/completions chat call
    # both succeed against the same running server — the two paths agree.
    assert test_result.is_successful is True
    assert test_result.message == "LLM provider connection succeeded."
    assert chat_result.content == '{"sql":"SELECT 1","confidence":0.9,"explanation":"ok"}'
    assert chat_result.usage is not None
    assert chat_result.usage.total_tokens == 18
    assert local_server.models_requests == ["/v1/models"]
    chat_call = local_server.chat_requests[0]
    assert chat_call["path"] == "/v1/chat/completions"
    # No key configured for a local server, so no Authorization header is sent.
    assert chat_call["authorization"] is None


def test_local_chat_parses_response_without_usage(
    local_server: _LocalServerState,
    session: Session,
    settings: Settings,
) -> None:
    def responder(_body: dict[str, object]) -> tuple[int, dict[str, object]]:
        return 200, {
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": "SELECT 1"}}
            ]
        }

    local_server.chat_responder = responder
    connection = _local_connection(session, settings, local_server.base_url)

    result = send_chat_request(connection, settings, _chat_request())

    assert result.content == "SELECT 1"
    assert result.usage is None


def test_local_chat_parses_alternate_finish_reason(
    local_server: _LocalServerState,
    session: Session,
    settings: Settings,
) -> None:
    def responder(_body: dict[str, object]) -> tuple[int, dict[str, object]]:
        return 200, {
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": "SELECT 1"},
                    "finish_reason": "length",
                }
            ]
        }

    local_server.chat_responder = responder
    connection = _local_connection(session, settings, local_server.base_url)

    result = send_chat_request(connection, settings, _chat_request())

    assert result.content == "SELECT 1"


def test_local_chat_surfaces_clear_error_on_malformed_response(
    local_server: _LocalServerState,
    session: Session,
    settings: Settings,
) -> None:
    local_server.chat_responder = lambda _body: (200, {"unexpected": "shape"})
    connection = _local_connection(session, settings, local_server.base_url)

    with pytest.raises(LLMClientError, match="choices"):
        send_chat_request(connection, settings, _chat_request())


def test_local_chat_slow_generation_times_out_then_succeeds_with_larger_budget(
    local_server: _LocalServerState,
    session: Session,
    settings: Settings,
) -> None:
    # The model "generates" slower than a cloud-tuned read budget but well within
    # the generous local budget — the exact divergence behind the reported bug.
    local_server.chat_delay_seconds = 0.6
    connection = _local_connection(session, settings, local_server.base_url)

    with pytest.raises(LLMClientError) as excinfo:
        send_chat_request(connection, settings, _chat_request(timeout_seconds=0.2))

    # The read timeout surfaces a clear, actionable message that points local
    # operators at the tunable timeout rather than a bare exception class name.
    message = str(excinfo.value)
    assert "timed out" in message
    assert "LOCAL_LLM_TIMEOUT_SECONDS" in message

    # The same server succeeds once the read budget covers the slow generation.
    result = send_chat_request(connection, settings, _chat_request(timeout_seconds=3.0))
    assert result.content == '{"sql":"SELECT 1","confidence":0.9,"explanation":"ok"}'


def test_local_connection_test_still_fails_closed_on_unreachable_server(
    session: Session,
    settings: Settings,
) -> None:
    # Sanity check that the test path (the thing that "passes" in the bug report)
    # is a genuine reachability probe, not an unconditional success.
    connection = _local_connection(session, settings, "http://127.0.0.1:9/v1")
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: (_ for _ in ()).throw(
                httpx.ConnectError("refused", request=request)
            )
        )
    )

    result = check_llm_provider_connection(connection, settings, client)

    assert result.is_successful is False
    assert "failed" in result.message
