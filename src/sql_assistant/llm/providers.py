from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol, cast
from urllib.parse import quote, urlencode

from sql_assistant.platform.models import LLMProviderType


@dataclass(frozen=True)
class LLMProviderConfig:
    provider_id: str
    provider_type: str
    display_name: str
    default_model: str


@dataclass(frozen=True)
class SQLGenerationRequest:
    question: str
    dialect: str
    schema_context: str
    memory_context: str | None = None


@dataclass(frozen=True)
class SQLGenerationResult:
    sql: str
    rationale_summary: str | None = None


@dataclass(frozen=True)
class LLMMessage:
    """Provider-agnostic chat message."""

    role: str
    content: str


@dataclass(frozen=True)
class LLMChatRequest:
    """Provider-agnostic chat generation request."""

    model: str
    messages: list[LLMMessage]
    temperature: float = 0
    response_format: str | None = None
    max_tokens: int | None = None
    timeout_seconds: float | None = None
    seed: int | None = None
    top_p: float | None = None
    reasoning_effort: str | None = None


@dataclass(frozen=True)
class LLMChatResult:
    """Provider-agnostic chat generation result."""

    content: str
    usage: LLMUsageMetadata | None = None
    raw_response: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMUsageMetadata:
    """Provider-normalized token usage metadata."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None


@dataclass(frozen=True)
class LLMHTTPPayload:
    """Provider-specific HTTP request payload built from a generic chat request."""

    path: str
    headers: dict[str, str]
    json_body: dict[str, object]


class LLMProvider(Protocol):
    """Common surface for OpenAI, Anthropic, Gemini, local, and compatible providers."""

    config: LLMProviderConfig

    def validate_key(self) -> None: ...

    def generate_sql(self, request: SQLGenerationRequest) -> SQLGenerationResult: ...


class LLMProviderAdapter(Protocol):
    """Adapter surface that hides provider-specific chat request formats."""

    provider_type: LLMProviderType

    def build_chat_payload(self, request: LLMChatRequest, api_key: str) -> LLMHTTPPayload:
        """Build provider-specific HTTP payload from a generic chat request."""

        ...


class OpenAIChatAdapter:
    """Build OpenAI-compatible chat completion payloads."""

    provider_type = LLMProviderType.OPENAI

    def build_chat_payload(self, request: LLMChatRequest, api_key: str) -> LLMHTTPPayload:
        """Build an OpenAI chat completions payload."""

        body: dict[str, object] = {
            "model": request.model,
            "messages": [_message_to_openai(message) for message in request.messages],
        }
        if request.reasoning_effort is not None:
            # Reasoning models (o-series / gpt-5-class) require
            # `max_completion_tokens` and reject a non-default `temperature` /
            # `top_p`, so omit the sampling controls and translate the token cap.
            body["reasoning_effort"] = request.reasoning_effort
            if request.max_tokens is not None:
                body["max_completion_tokens"] = request.max_tokens
        else:
            body["temperature"] = request.temperature
            if request.max_tokens is not None:
                body["max_tokens"] = request.max_tokens
            if request.top_p is not None:
                body["top_p"] = request.top_p
        if request.seed is not None:
            body["seed"] = request.seed
        if request.response_format == "json":
            body["response_format"] = {"type": "json_object"}

        # Local model servers (Ollama, LM Studio, …) need no key, so only send
        # the Authorization header when one is configured.
        headers: dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return LLMHTTPPayload(
            path="/chat/completions",
            headers=headers,
            json_body=body,
        )


class OpenAICompatibleChatAdapter(OpenAIChatAdapter):
    """Build OpenAI-compatible provider chat completion payloads."""

    provider_type = LLMProviderType.OPENAI_COMPATIBLE


class GroqChatAdapter(OpenAIChatAdapter):
    """Build Groq chat completion payloads through its OpenAI-compatible API."""

    provider_type = LLMProviderType.GROQ


class AnthropicChatAdapter:
    """Build Anthropic messages payloads."""

    provider_type = LLMProviderType.ANTHROPIC

    def build_chat_payload(self, request: LLMChatRequest, api_key: str) -> LLMHTTPPayload:
        """Build an Anthropic messages payload."""

        system_messages = [
            message.content for message in request.messages if message.role == "system"
        ]
        chat_messages = [
            _message_to_anthropic(message)
            for message in request.messages
            if message.role != "system"
        ]
        body: dict[str, object] = {
            "model": request.model,
            "messages": chat_messages,
            "temperature": request.temperature,
            "max_tokens": request.max_tokens or 1024,
        }
        if request.top_p is not None:
            body["top_p"] = request.top_p
        if system_messages:
            body["system"] = "\n\n".join(system_messages)

        return LLMHTTPPayload(
            path="/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            json_body=body,
        )


class GoogleChatAdapter:
    """Build Google Gemini generateContent payloads."""

    provider_type = LLMProviderType.GOOGLE

    def build_chat_payload(self, request: LLMChatRequest, api_key: str) -> LLMHTTPPayload:
        """Build a Gemini generateContent payload."""

        system_messages = [
            message.content for message in request.messages if message.role == "system"
        ]
        body: dict[str, object] = {
            "contents": [
                _message_to_google(message)
                for message in request.messages
                if message.role != "system"
            ],
            "generationConfig": {
                "temperature": request.temperature,
            },
        }
        if request.max_tokens is not None:
            body["generationConfig"] = {
                **cast(dict[str, object], body["generationConfig"]),
                "maxOutputTokens": request.max_tokens,
            }
        if request.top_p is not None:
            body["generationConfig"] = {
                **cast(dict[str, object], body["generationConfig"]),
                "topP": request.top_p,
            }
        if request.seed is not None:
            body["generationConfig"] = {
                **cast(dict[str, object], body["generationConfig"]),
                "seed": request.seed,
            }
        if system_messages:
            body["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_messages)}],
            }

        encoded_model = quote(request.model, safe="")
        encoded_query = urlencode({"key": api_key})

        return LLMHTTPPayload(
            path=f"/models/{encoded_model}:generateContent?{encoded_query}",
            headers={},
            json_body=body,
        )


def create_llm_provider_adapter(provider_type: LLMProviderType) -> LLMProviderAdapter:
    """Create a chat adapter for a supported LLM provider type."""

    if provider_type == LLMProviderType.OPENAI:
        return OpenAIChatAdapter()
    if provider_type in (LLMProviderType.OPENAI_COMPATIBLE, LLMProviderType.LOCAL):
        return OpenAICompatibleChatAdapter()
    if provider_type == LLMProviderType.GROQ:
        return GroqChatAdapter()
    if provider_type == LLMProviderType.ANTHROPIC:
        return AnthropicChatAdapter()
    if provider_type == LLMProviderType.GOOGLE:
        return GoogleChatAdapter()
    raise ValueError(f"Unsupported LLM provider type: {provider_type.value}")


def _message_to_openai(message: LLMMessage) -> dict[str, str]:
    """Convert a generic message to OpenAI chat format."""

    return {"role": message.role, "content": message.content}


def _message_to_anthropic(message: LLMMessage) -> dict[str, str]:
    """Convert a generic message to Anthropic messages format."""

    role = "assistant" if message.role == "assistant" else "user"
    return {"role": role, "content": message.content}


def _message_to_google(message: LLMMessage) -> dict[str, object]:
    """Convert a generic message to Gemini content format."""

    role = "model" if message.role == "assistant" else "user"
    return {"role": role, "parts": [{"text": message.content}]}
