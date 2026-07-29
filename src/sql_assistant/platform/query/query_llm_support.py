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
from sql_assistant.platform.models import LLMProviderConnection, LLMProviderType
from sql_assistant.platform.query.llm_judge_service import LLMJudgeChatSender

LLMChatSender = LLMJudgeChatSender


def _safe_llm_error_detail(error: LLMClientError) -> str:
    """Return a provider error summary that does not include request payloads or secrets."""

    detail = str(error).strip()
    return detail or error.__class__.__name__


def resolve_pipeline_timeout_seconds(
    settings: Settings,
    provider_type: LLMProviderType,
) -> float:
    """Return the total pipeline time budget for a provider.

    ``local`` servers cold-load and generate far slower than cloud APIs, so they
    use a single generous budget; every other provider keeps the cloud-tuned
    ``query_pipeline_timeout_seconds`` unchanged.
    """

    if provider_type == LLMProviderType.LOCAL:
        return settings.local_llm_timeout_seconds
    return settings.query_pipeline_timeout_seconds


def resolve_llm_stage_timeout_seconds(
    settings: Settings,
    provider_type: LLMProviderType,
    cloud_stage_timeout_seconds: float,
) -> float:
    """Return the per-stage LLM timeout cap for a provider.

    For ``local`` providers the generous local budget replaces the cloud-tuned
    stage cap so slow local generation is not aborted mid-request; cloud providers
    keep ``cloud_stage_timeout_seconds`` and stay byte-identical.
    """

    if provider_type == LLMProviderType.LOCAL:
        return settings.local_llm_timeout_seconds
    return cloud_stage_timeout_seconds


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
