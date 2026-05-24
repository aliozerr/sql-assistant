from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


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


class LLMProvider(Protocol):
    """Common surface for OpenAI, Anthropic, Gemini, local, and compatible providers."""

    config: LLMProviderConfig

    def validate_key(self) -> None: ...

    def generate_sql(self, request: SQLGenerationRequest) -> SQLGenerationResult: ...
