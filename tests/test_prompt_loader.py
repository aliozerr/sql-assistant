from __future__ import annotations

from sql_assistant.prompts import PromptName, load_prompt, render_prompt


def test_load_prompt_reads_known_prompt_template() -> None:
    prompt = load_prompt(PromptName.SQL_GENERATION)

    assert "You are a careful SQL generation assistant" in prompt
    assert "Confidence rubric" in prompt
    assert "{question}" in prompt


def test_render_prompt_fills_template_context() -> None:
    prompt = render_prompt(
        PromptName.SQL_GENERATION,
        {
            "question": "Show revenue",
            "dialect": "postgresql",
            "schema_context": "orders(id, total)",
            "routine_context": "none",
            "memory_context": "none",
            "conversation_context": "none",
        },
    )

    assert "Show revenue" in prompt
    assert "postgresql" in prompt
    assert "orders(id, total)" in prompt
    assert "{question}" not in prompt
