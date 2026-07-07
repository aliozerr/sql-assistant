from __future__ import annotations

from sql_assistant.prompts import PromptName, load_prompt, render_prompt


def test_load_prompt_reads_known_prompt_template() -> None:
    prompt = load_prompt(PromptName.SQL_GENERATION)

    assert "one safe read-only SQL query" in prompt
    assert "Confidence:" in prompt
    assert "{question}" in prompt


def test_load_prompt_reads_llm_judge_template() -> None:
    prompt = load_prompt(PromptName.LLM_JUDGE)

    assert "You are an LLM answer judge" in prompt
    assert "Return a JSON object with exactly these fields" in prompt
    assert "{generated_sql}" in prompt
    assert "advisory only" in prompt


def test_load_prompt_reads_visualization_planner_template() -> None:
    prompt = load_prompt(PromptName.VISUALIZATION_PLANNER)

    assert "You are a SQL Assistant visualization planner" in prompt
    assert "Return one minified JSON object" in prompt
    assert "{result_profile}" in prompt
    assert "JavaScript" in prompt


def test_load_prompt_reads_schema_context_selector_template() -> None:
    prompt = load_prompt(PromptName.SCHEMA_CONTEXT_SELECTOR)

    assert "You select database metadata" in prompt
    assert "Do not write SQL" in prompt
    assert "{schema_catalog}" in prompt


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
            "clarification_directive": "",
            "response_language_directive": "",
        },
    )

    assert "Show revenue" in prompt
    assert "postgresql" in prompt
    assert "orders(id, total)" in prompt
    assert "{question}" not in prompt
    assert "{clarification_directive}" not in prompt
    assert "{response_language_directive}" not in prompt


def test_render_llm_judge_prompt_fills_bounded_context() -> None:
    prompt = render_prompt(
        PromptName.LLM_JUDGE,
        {
            "question": "Show top customers",
            "generated_sql": "SELECT customer, total FROM customers ORDER BY total DESC LIMIT 10",
            "sql_generation_metadata": '{"confidence": 0.91}',
            "schema_context": "customers(customer, total)",
            "execution_context": '{"row_count": 2, "duration_ms": 12}',
            "result_context": '[{"customer": "Acme", "total": 42}]',
            "answer": "Acme is the top customer with 42.",
            "memory_context": "none",
            "deterministic_context": '{"quality_judge": {"status": "passed"}}',
            "conversation_context": "none",
        },
    )

    assert "Show top customers" in prompt
    assert "SELECT customer, total FROM customers" in prompt
    assert "Acme is the top customer with 42." in prompt
    assert "{generated_sql}" not in prompt
