from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path


class PromptName(StrEnum):
    """Supported prompt template names."""

    SQL_GENERATION = "sql_generation"
    ANSWER_SYNTHESIS = "answer_synthesis"
    METADATA_SUMMARIZATION = "metadata_summarization"
    SCHEMA_CONTEXT_SELECTOR = "schema_context_selector"
    LLM_JUDGE = "llm_judge"
    VISUALIZATION_PLANNER = "visualization_planner"
    FOLLOWUP_SUGGESTIONS = "followup_suggestions"


PROMPTS_DIR = Path(__file__).resolve().parent


@lru_cache
def load_prompt(prompt_name: PromptName) -> str:
    """Load a prompt template from the local prompts directory."""

    prompt_path = PROMPTS_DIR / f"{prompt_name.value}.md"
    return prompt_path.read_text(encoding="utf-8")


def render_prompt(prompt_name: PromptName, context: dict[str, object]) -> str:
    """Render a prompt template with a minimal string format context."""

    template = load_prompt(prompt_name)
    return template.format(**context)
