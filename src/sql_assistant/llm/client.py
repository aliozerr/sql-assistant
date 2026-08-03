from __future__ import annotations

import json
import time
from collections.abc import Mapping
from dataclasses import replace
from typing import cast

import httpx

from sql_assistant.core.config import Settings
from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMChatResult,
    LLMUsageMetadata,
    create_llm_provider_adapter,
)
from sql_assistant.platform.metadata.llm_provider_service import (
    UnsupportedLLMProviderBaseURLError,
    decrypt_llm_provider_api_key,
    normalize_provider_base_url,
)
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType

OPENAI_BASE_URL = "https://api.openai.com/v1"
ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1"
GOOGLE_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
GROQ_BASE_URL = "https://api.groq.com/openai/v1"

# Transient transport failures worth retrying — a connection/network blip or a
# provider that briefly refuses connections. ReadTimeout is intentionally
# excluded: it means the model is slow, and retrying would multiply the wait.
_RETRYABLE_NETWORK_ERRORS = (
    httpx.ConnectError,
    httpx.ConnectTimeout,
    httpx.ReadError,
    httpx.WriteError,
    httpx.WriteTimeout,
    httpx.PoolTimeout,
    httpx.RemoteProtocolError,
    httpx.ProxyError,
)
# Transient server-side responses: rate limiting and gateway/server errors.
_RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


class LLMClientError(RuntimeError):
    """Raised when an LLM provider request cannot be completed."""


def send_chat_request(
    connection: LLMProviderConnection,
    settings: Settings,
    request: LLMChatRequest,
    client: httpx.Client | None = None,
) -> LLMChatResult:
    """Send a generic chat request through a stored provider connection."""

    resolved_request = _resolve_request_model(connection, request)
    resolved_request = _resolve_request_format(connection, settings, resolved_request)
    adapter = create_llm_provider_adapter(connection.provider_type)
    api_key = decrypt_llm_provider_api_key(connection, settings)
    payload = adapter.build_chat_payload(resolved_request, api_key)
    url = _join_base_url(_resolve_base_url(connection, settings), payload.path)

    owns_client = client is None
    timeout_seconds = resolved_request.timeout_seconds or 30
    # Short connect timeout, full read budget: a hung/unreachable provider then
    # fails in seconds instead of holding the worker for the entire read window.
    connect_timeout = min(settings.llm_connect_timeout_seconds, timeout_seconds)
    http_client = client or httpx.Client(
        timeout=httpx.Timeout(timeout_seconds, connect=connect_timeout)
    )
    try:
        response = _post_with_retries(
            http_client,
            url,
            payload.headers,
            payload.json_body,
            max_retries=max(0, settings.llm_request_max_retries),
            backoff_seconds=max(0.0, settings.llm_retry_backoff_seconds),
        )
    except httpx.HTTPStatusError as error:
        raise LLMClientError(
            f"LLM provider request failed: HTTP {error.response.status_code}"
        ) from error
    except httpx.ReadTimeout as error:
        # The connection succeeded but the model did not finish generating within
        # the read budget — the common local-server failure mode (slow model load
        # and generation), distinct from an unreachable provider.
        raise LLMClientError(
            _read_timeout_error_message(connection.provider_type, timeout_seconds)
        ) from error
    except httpx.RequestError as error:
        raise LLMClientError(
            f"LLM provider request failed: {error.__class__.__name__}"
        ) from error
    finally:
        if owns_client:
            http_client.close()

    try:
        response_json = response.json()
    except ValueError as error:
        raise LLMClientError("LLM provider response was not valid JSON.") from error
    if not isinstance(response_json, dict):
        raise LLMClientError("LLM provider response was not a JSON object.")
    return LLMChatResult(
        content=_extract_response_content(connection.provider_type, response_json),
        usage=_extract_usage_metadata(connection.provider_type, response_json),
        raw_response=cast(dict[str, object], response_json),
    )


def _read_timeout_error_message(
    provider_type: LLMProviderType,
    timeout_seconds: float,
) -> str:
    """Return an actionable read-timeout message, with a tuning hint for local servers."""

    message = f"LLM provider request timed out after {timeout_seconds:g}s"
    if provider_type == LLMProviderType.LOCAL:
        return (
            f"{message}. Local models can be slow to load and generate; raise "
            "LOCAL_LLM_TIMEOUT_SECONDS or use a smaller/faster model."
        )
    return f"{message}."


def _post_with_retries(
    http_client: httpx.Client,
    url: str,
    headers: Mapping[str, str],
    json_body: object,
    *,
    max_retries: int,
    backoff_seconds: float,
) -> httpx.Response:
    """POST to the provider, retrying transient failures with exponential backoff.

    A transient connection/network error or a 429/5xx response is retried up to
    ``max_retries`` times; everything else (and the final attempt) propagates so
    the caller can surface it. Non-retryable HTTP statuses (e.g. 401/400) fail
    immediately.
    """

    for attempt in range(max_retries + 1):
        try:
            response = http_client.post(url, headers=headers, json=json_body)
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as error:
            if attempt == max_retries or error.response.status_code not in _RETRYABLE_STATUS_CODES:
                raise
        except _RETRYABLE_NETWORK_ERRORS:
            if attempt == max_retries:
                raise
        if backoff_seconds > 0:
            time.sleep(backoff_seconds * (2**attempt))
    raise LLMClientError("LLM provider request failed after retries.")


def _resolve_request_model(
    connection: LLMProviderConnection,
    request: LLMChatRequest,
) -> LLMChatRequest:
    """Use a connection default model when a request does not specify one."""

    if request.model:
        return request
    if connection.default_model:
        return replace(request, model=connection.default_model)
    raise LLMClientError("LLM model is required.")


def supports_json_response_format(
    provider_type: LLMProviderType,
    settings: Settings,
) -> bool:
    """Return whether a provider should receive a JSON ``response_format`` hint.

    Single source of truth shared with the query pipeline so the format the
    pipeline decides to request and the format the client actually sends cannot
    diverge. OpenAI-compatible endpoints vary in JSON-mode support, so it is
    gated behind a setting; first-party providers support it.
    """

    if (
        provider_type in (LLMProviderType.OPENAI_COMPATIBLE, LLMProviderType.LOCAL)
        and not settings.openai_compatible_json_mode_enabled
    ):
        return False
    return True


def _resolve_request_format(
    connection: LLMProviderConnection,
    settings: Settings,
    request: LLMChatRequest,
) -> LLMChatRequest:
    """Normalize provider request features that are not universally compatible."""

    if request.response_format == "json" and not supports_json_response_format(
        connection.provider_type, settings
    ):
        return replace(request, response_format=None)
    return request


def _resolve_base_url(connection: LLMProviderConnection, settings: Settings) -> str:
    """Return the base URL used for provider chat calls."""

    if connection.provider_type in (LLMProviderType.OPENAI_COMPATIBLE, LLMProviderType.LOCAL):
        try:
            resolved_url = normalize_provider_base_url(
                connection.provider_type,
                connection.base_url,
                settings,
            )
        except UnsupportedLLMProviderBaseURLError as error:
            raise LLMClientError(str(error)) from error
        if resolved_url is None:
            raise LLMClientError(
                "Base URL is required for OpenAI-compatible and local providers."
            )
        return resolved_url
    if connection.provider_type == LLMProviderType.OPENAI:
        return OPENAI_BASE_URL
    if connection.provider_type == LLMProviderType.ANTHROPIC:
        return ANTHROPIC_BASE_URL
    if connection.provider_type == LLMProviderType.GOOGLE:
        return GOOGLE_BASE_URL
    if connection.provider_type == LLMProviderType.GROQ:
        return GROQ_BASE_URL
    raise LLMClientError(f"Unsupported LLM provider type: {connection.provider_type.value}")


def _join_base_url(base_url: str, path: str) -> str:
    """Join a provider base URL and adapter path."""

    return f"{base_url.rstrip('/')}/{path.lstrip('/')}"


def _extract_response_content(
    provider_type: LLMProviderType,
    response_json: Mapping[str, object],
) -> str:
    """Extract assistant text from a provider-specific chat response."""

    if provider_type in {
        LLMProviderType.OPENAI,
        LLMProviderType.GROQ,
        LLMProviderType.OPENAI_COMPATIBLE,
        LLMProviderType.LOCAL,
    }:
        return _extract_openai_content(response_json)
    if provider_type == LLMProviderType.ANTHROPIC:
        return _extract_anthropic_content(response_json)
    if provider_type == LLMProviderType.GOOGLE:
        return _extract_google_content(response_json)
    raise LLMClientError(f"Unsupported LLM provider type: {provider_type.value}")


def _extract_usage_metadata(
    provider_type: LLMProviderType,
    response_json: Mapping[str, object],
) -> LLMUsageMetadata | None:
    """Extract provider token usage when the response exposes it."""

    if provider_type in {
        LLMProviderType.OPENAI,
        LLMProviderType.GROQ,
        LLMProviderType.OPENAI_COMPATIBLE,
        LLMProviderType.LOCAL,
    }:
        usage = response_json.get("usage")
        if not isinstance(usage, dict):
            return None
        input_tokens = _int_value(usage, "prompt_tokens")
        output_tokens = _int_value(usage, "completion_tokens")
        total_tokens = _int_value(usage, "total_tokens")
        return _usage_or_none(
            input_tokens,
            output_tokens,
            total_tokens
            if total_tokens is not None
            else _sum_tokens(input_tokens, output_tokens),
        )
    if provider_type == LLMProviderType.ANTHROPIC:
        usage = response_json.get("usage")
        if not isinstance(usage, dict):
            return None
        input_tokens = _int_value(usage, "input_tokens")
        output_tokens = _int_value(usage, "output_tokens")
        return _usage_or_none(
            input_tokens,
            output_tokens,
            _sum_tokens(input_tokens, output_tokens),
        )
    if provider_type == LLMProviderType.GOOGLE:
        usage = response_json.get("usageMetadata")
        if not isinstance(usage, dict):
            return None
        input_tokens = _int_value(usage, "promptTokenCount")
        output_tokens = _int_value(usage, "candidatesTokenCount")
        total_tokens = _int_value(usage, "totalTokenCount")
        return _usage_or_none(
            input_tokens,
            output_tokens,
            total_tokens
            if total_tokens is not None
            else _sum_tokens(input_tokens, output_tokens),
        )
    return None


def _extract_openai_content(response_json: Mapping[str, object]) -> str:
    """Extract assistant text from an OpenAI-compatible response."""

    choices = _list_value(response_json, "choices")
    first_choice = _mapping_at(choices, 0)
    message = _mapping_value(first_choice, "message")
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        joined_content = _join_openai_content_parts(content)
        if joined_content:
            return joined_content
    parsed = message.get("parsed")
    if isinstance(parsed, dict):
        return json.dumps(parsed)
    text = first_choice.get("text")
    if isinstance(text, str) and text.strip():
        return text
    # A `reasoning_content`/`reasoning` field is the model's internal
    # chain-of-thought, not the answer, and is deliberately NOT used as content:
    # surfacing it would leak reasoning into SQL/answers, and its presence with an
    # empty `content` means the model never produced a final answer. Fall through
    # to raise so the caller uses its deterministic fallback instead.
    refusal = message.get("refusal")
    if isinstance(refusal, str) and refusal.strip():
        raise LLMClientError("OpenAI-compatible response refused the request.")
    finish_reason = first_choice.get("finish_reason")
    detail = (
        f" finish_reason={finish_reason}"
        if isinstance(finish_reason, str) and finish_reason
        else ""
    )
    raise LLMClientError(f"OpenAI response did not include assistant content.{detail}")


def _join_openai_content_parts(parts: list[object]) -> str:
    """Join text parts from newer OpenAI-compatible message content arrays."""

    text_parts: list[str] = []
    for part in parts:
        if isinstance(part, str):
            text_parts.append(part)
            continue
        if not isinstance(part, dict):
            continue
        text = part.get("text")
        if isinstance(text, str):
            text_parts.append(text)
            continue
        nested_text = part.get("content")
        if isinstance(nested_text, str):
            text_parts.append(nested_text)
    return "".join(text_parts).strip()


def _extract_anthropic_content(response_json: Mapping[str, object]) -> str:
    """Extract assistant text from an Anthropic response.

    Concatenates every ``text`` block and skips non-text blocks (``thinking``,
    ``redacted_thinking``, ``tool_use``). Reading only ``content[0]`` breaks when
    extended thinking is enabled because block 0 is then a thinking block.
    """

    content_blocks = _list_value(response_json, "content")
    text_parts = [
        block["text"]
        for block in content_blocks
        if isinstance(block, dict)
        and isinstance(block.get("text"), str)
        and block.get("type") in (None, "text")
    ]
    if text_parts:
        return "".join(text_parts)
    raise LLMClientError("Anthropic response did not include assistant content.")


def _extract_google_content(response_json: Mapping[str, object]) -> str:
    """Extract assistant text from a Gemini response."""

    candidates = _list_value(response_json, "candidates")
    first_candidate = _mapping_at(candidates, 0)
    content = _mapping_value(first_candidate, "content")
    parts = _list_value(content, "parts")
    first_part = _mapping_at(parts, 0)
    text = first_part.get("text")
    if isinstance(text, str):
        return text
    raise LLMClientError("Google response did not include assistant content.")


def _usage_or_none(
    input_tokens: int | None,
    output_tokens: int | None,
    total_tokens: int | None,
) -> LLMUsageMetadata | None:
    if input_tokens is None and output_tokens is None and total_tokens is None:
        return None
    return LLMUsageMetadata(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
    )


def _sum_tokens(input_tokens: int | None, output_tokens: int | None) -> int | None:
    if input_tokens is None or output_tokens is None:
        return None
    return input_tokens + output_tokens


def _int_value(mapping: Mapping[str, object], key: str) -> int | None:
    value = mapping.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value >= 0:
        return value
    return None


def _list_value(mapping: Mapping[str, object], key: str) -> list[object]:
    """Return a list value from a response mapping."""

    value = mapping.get(key)
    if isinstance(value, list):
        return value
    raise LLMClientError(f"LLM response field '{key}' was missing or invalid.")


def _mapping_value(mapping: Mapping[str, object], key: str) -> Mapping[str, object]:
    """Return a mapping value from a response mapping."""

    value = mapping.get(key)
    if isinstance(value, dict):
        return cast(dict[str, object], value)
    raise LLMClientError(f"LLM response field '{key}' was missing or invalid.")


def _mapping_at(values: list[object], index: int) -> Mapping[str, object]:
    """Return a mapping item from a response list."""

    try:
        value = values[index]
    except IndexError as error:
        raise LLMClientError("LLM response list was empty.") from error
    if isinstance(value, dict):
        return cast(dict[str, object], value)
    raise LLMClientError("LLM response list item was invalid.")
