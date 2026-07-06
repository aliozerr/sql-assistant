"""Shared LLM request/response support helpers for the query pipeline.

Extracted from query_pipeline_service so the pipeline and its broken-out stages
(e.g. the schema context selector) can share the chat-sender type and the small
request-shaping/response-coercion helpers without importing the pipeline module
back (which would create an import cycle).
"""

from __future__ import annotations

from typing import cast

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, supports_json_response_format
from sql_assistant.platform.models import LLMProviderConnection
from sql_assistant.platform.query.llm_judge_service import LLMJudgeChatSender

LLMChatSender = LLMJudgeChatSender


def _safe_llm_error_detail(error: LLMClientError) -> str:
    """Return a provider error summary that does not include request payloads or secrets."""

    detail = str(error).strip()
    return detail or error.__class__.__name__


def _json_response_format_for_connection(
    llm_connection: LLMProviderConnection,
    settings: Settings,
) -> str | None:
    """Return JSON mode only when the provider should receive response_format."""

    if not supports_json_response_format(llm_connection.provider_type, settings):
        return None
    return "json"


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return cast(float | None, None)
