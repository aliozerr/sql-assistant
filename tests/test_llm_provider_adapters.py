from __future__ import annotations

from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMMessage,
    create_llm_provider_adapter,
)
from sql_assistant.platform.models import LLMProviderType


def test_openai_adapter_builds_chat_completion_payload() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.OPENAI)
    request = LLMChatRequest(
        model="gpt-4.1",
        messages=[
            LLMMessage(role="system", content="Return JSON."),
            LLMMessage(role="user", content="Write SQL."),
        ],
        response_format="json",
        temperature=0,
        max_tokens=256,
        seed=7,
        top_p=1.0,
    )

    payload = adapter.build_chat_payload(request, api_key="sk-test")

    assert payload.path == "/chat/completions"
    assert payload.headers == {"Authorization": "Bearer sk-test"}
    assert payload.json_body["model"] == "gpt-4.1"
    assert payload.json_body["response_format"] == {"type": "json_object"}
    assert payload.json_body["temperature"] == 0
    assert payload.json_body["max_tokens"] == 256
    assert payload.json_body["seed"] == 7
    assert payload.json_body["top_p"] == 1.0
    assert "reasoning_effort" not in payload.json_body
    assert "max_completion_tokens" not in payload.json_body
    assert payload.json_body["messages"] == [
        {"role": "system", "content": "Return JSON."},
        {"role": "user", "content": "Write SQL."},
    ]


def test_local_adapter_omits_authorization_header_without_api_key() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.LOCAL)
    request = LLMChatRequest(
        model="llama3.1",
        messages=[LLMMessage(role="user", content="Write SQL.")],
    )

    without_key = adapter.build_chat_payload(request, api_key="")
    assert without_key.headers == {}

    with_key = adapter.build_chat_payload(request, api_key="local-secret")
    assert with_key.headers == {"Authorization": "Bearer local-secret"}


def test_openai_adapter_uses_reasoning_model_params_when_effort_set() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.OPENAI)
    request = LLMChatRequest(
        model="o4-mini",
        messages=[LLMMessage(role="user", content="Write SQL.")],
        temperature=0,
        max_tokens=256,
        top_p=1.0,
        seed=7,
        reasoning_effort="low",
    )

    payload = adapter.build_chat_payload(request, api_key="sk-test")

    # Reasoning models reject max_tokens/temperature/top_p and want
    # max_completion_tokens instead.
    assert payload.json_body["reasoning_effort"] == "low"
    assert payload.json_body["max_completion_tokens"] == 256
    assert payload.json_body["seed"] == 7
    assert "max_tokens" not in payload.json_body
    assert "temperature" not in payload.json_body
    assert "top_p" not in payload.json_body


def test_openai_adapter_omits_sampling_controls_when_unset() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.OPENAI)
    request = LLMChatRequest(
        model="gpt-4.1",
        messages=[LLMMessage(role="user", content="Write SQL.")],
    )

    payload = adapter.build_chat_payload(request, api_key="sk-test")

    assert "seed" not in payload.json_body
    assert "top_p" not in payload.json_body
    assert "reasoning_effort" not in payload.json_body
    assert payload.json_body["messages"] == [
        {"role": "user", "content": "Write SQL."},
    ]


def test_anthropic_adapter_moves_system_message_to_system_field() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.ANTHROPIC)
    request = LLMChatRequest(
        model="claude-sonnet-4-5",
        messages=[
            LLMMessage(role="system", content="You are careful."),
            LLMMessage(role="user", content="Write SQL."),
        ],
        max_tokens=512,
    )

    payload = adapter.build_chat_payload(request, api_key="anthropic-secret")

    assert payload.path == "/messages"
    assert payload.headers == {
        "x-api-key": "anthropic-secret",
        "anthropic-version": "2023-06-01",
    }
    assert payload.json_body["system"] == "You are careful."
    assert payload.json_body["messages"] == [{"role": "user", "content": "Write SQL."}]
    assert payload.json_body["max_tokens"] == 512


def test_google_adapter_builds_generate_content_payload() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.GOOGLE)
    request = LLMChatRequest(
        model="gemini-2.5-pro",
        messages=[
            LLMMessage(role="system", content="Return JSON."),
            LLMMessage(role="user", content="Write SQL."),
            LLMMessage(role="assistant", content="SELECT 1"),
        ],
        max_tokens=128,
    )

    payload = adapter.build_chat_payload(request, api_key="google-secret")

    assert payload.path == "/models/gemini-2.5-pro:generateContent?key=google-secret"
    assert payload.headers == {}
    assert payload.json_body["systemInstruction"] == {
        "parts": [{"text": "Return JSON."}],
    }
    assert payload.json_body["contents"] == [
        {"role": "user", "parts": [{"text": "Write SQL."}]},
        {"role": "model", "parts": [{"text": "SELECT 1"}]},
    ]
    assert payload.json_body["generationConfig"] == {
        "temperature": 0,
        "maxOutputTokens": 128,
    }


def test_google_adapter_url_encodes_model_path_and_api_key_query() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.GOOGLE)
    request = LLMChatRequest(
        model="publishers/google/models/gemini?variant=flash",
        messages=[LLMMessage(role="user", content="Hello")],
    )

    payload = adapter.build_chat_payload(request, api_key="google secret+key")

    assert (
        payload.path
        == "/models/publishers%2Fgoogle%2Fmodels%2Fgemini%3Fvariant%3Dflash"
        ":generateContent?key=google+secret%2Bkey"
    )


def test_openai_compatible_adapter_uses_openai_payload_shape() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.OPENAI_COMPATIBLE)
    request = LLMChatRequest(
        model="local-model",
        messages=[LLMMessage(role="user", content="Hello")],
    )

    payload = adapter.build_chat_payload(request, api_key="local-secret")

    assert payload.path == "/chat/completions"
    assert payload.headers == {"Authorization": "Bearer local-secret"}
    assert payload.json_body["messages"] == [{"role": "user", "content": "Hello"}]


def test_groq_adapter_uses_openai_payload_shape() -> None:
    adapter = create_llm_provider_adapter(LLMProviderType.GROQ)
    request = LLMChatRequest(
        model="openai/gpt-oss-120b",
        messages=[LLMMessage(role="user", content="Hello")],
    )

    payload = adapter.build_chat_payload(request, api_key="groq-secret")

    assert payload.path == "/chat/completions"
    assert payload.headers == {"Authorization": "Bearer groq-secret"}
    assert payload.json_body["model"] == "openai/gpt-oss-120b"
