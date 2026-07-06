"""Approved-memory and conversation prompt-context serialization.

Extracted from query_pipeline_service: turns retrieved approved query memories
and recent conversation SQL into SQL-generation prompt context and trace
metadata, and derives the schema tables those sources require.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence

from sql_assistant.platform.memory.query_memory_retrieval_service import QueryMemoryRetrievalResult
from sql_assistant.platform.models import ChatMessage
from sql_assistant.platform.query.conversation_context_service import (
    DEFAULT_CONVERSATION_CONTEXT_MESSAGE_LIMIT,
)
from sql_assistant.platform.query.query_sql_analysis import (
    _join_hints,
    _referenced_column_names,
    _referenced_table_names,
    _sql_equivalent_text,
    get_sqlglot_dialect,
)


def serialize_memory_context(memory_retrieval: QueryMemoryRetrievalResult) -> str:
    """Serialize approved query memories for SQL generation prompt context."""

    prompt_matches = [
        match
        for match in memory_retrieval.matches
        if match.schema_hash_matches is not False
    ]
    if not prompt_matches:
        return "none"
    strongest_match = prompt_matches[0]
    is_strong_schema_match = strongest_match.score >= memory_retrieval.strong_similarity
    strategy = {
        "action": "adapt_top_sql" if is_strong_schema_match else "example_guided_generation",
        "top_memory_id": str(strongest_match.candidate.id),
        "top_similarity_score": strongest_match.score,
        "strong_similarity_threshold": memory_retrieval.strong_similarity,
        "require_schema_compatibility": True,
    }
    return json.dumps(
        {
            "strategy": strategy,
            "examples": [
                {
                    "memory_id": str(match.candidate.id),
                    "similarity_score": match.score,
                    "is_strong_match": match.score
                    >= memory_retrieval.strong_similarity,
                    "question": match.candidate.question,
                    "approved_sql": match.candidate.sql,
                    "tables_used": sorted(
                        _referenced_table_names(
                            match.candidate.sql,
                            get_sqlglot_dialect(
                                match.candidate.database_provider_type
                            ),
                        )
                    ),
                    "columns_used": sorted(
                        _referenced_column_names(
                            match.candidate.sql,
                            get_sqlglot_dialect(
                                match.candidate.database_provider_type
                            ),
                        )
                    ),
                    "join_hints": _join_hints(
                        match.candidate.sql,
                        get_sqlglot_dialect(
                            match.candidate.database_provider_type
                        ),
                    ),
                    "explanation": match.candidate.generation_metadata_json.get(
                        "explanation"
                    ),
                    "schema_hash": match.candidate.schema_hash,
                    "schema_hash_matches": match.schema_hash_matches,
                    "dialect": match.candidate.database_provider_type.value,
                }
                for match in prompt_matches
            ],
            "instruction": (
                "If strategy.action is adapt_top_sql, use the top approved_sql "
                "as the primary starting point instead of generating from scratch. "
                "Change only filters, grouping, selected columns, ordering, or "
                "limits required by the current question and metadata. If "
                "strategy.action is "
                "example_guided_generation, use the examples as patterns and "
                "generate SQL from the provided metadata."
            ),
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def serialize_memory_strategy_metadata(
    memory_retrieval: QueryMemoryRetrievalResult,
    *,
    dialect: str,
    required_table_sources: Mapping[str, Sequence[str]],
    generated_sql: str | None = None,
) -> dict[str, object]:
    """Serialize trace metadata for approved-memory SQL reuse strategy."""

    prompt_matches = [
        match
        for match in memory_retrieval.matches
        if match.schema_hash_matches is not False
    ]
    if not prompt_matches:
        return {
            "action": "none",
            "adapted_from_memory_id": None,
            "top_similarity_score": None,
            "memory_sql_reused": False,
            "memory_tables_added_to_schema_context": [],
        }
    top_match = prompt_matches[0]
    action = (
        "adapt_top_sql"
        if top_match.score >= memory_retrieval.strong_similarity
        else "example_guided_generation"
    )
    memory_tables = sorted(
        table_name
        for table_name, sources in required_table_sources.items()
        if "memory" in sources
    )
    return {
        "action": action,
        "adapted_from_memory_id": str(top_match.candidate.id)
        if action == "adapt_top_sql"
        else None,
        "top_similarity_score": top_match.score,
        "memory_sql_reused": _sql_equivalent_text(
            generated_sql,
            top_match.candidate.sql,
        ),
        "memory_tables_added_to_schema_context": memory_tables,
        "tables_used": sorted(_referenced_table_names(top_match.candidate.sql, dialect)),
        "columns_used": sorted(_referenced_column_names(top_match.candidate.sql, dialect)),
    }


def serialize_memory_retrieval_metadata(
    memory_retrieval: QueryMemoryRetrievalResult,
) -> dict[str, object]:
    """Serialize memory retrieval metadata for assistant message storage."""

    return {
        "status": memory_retrieval.status,
        "backend": memory_retrieval.backend,
        "top_k": memory_retrieval.top_k,
        "min_similarity": memory_retrieval.min_similarity,
        "strong_similarity": memory_retrieval.strong_similarity,
        "matched_memory_ids": [
            str(match.candidate.id) for match in memory_retrieval.matches
        ],
        "matches": [
            {
                "id": str(match.candidate.id),
                "score": match.score,
                "schema_hash": match.candidate.schema_hash,
                "schema_hash_matches": match.schema_hash_matches,
            }
            for match in memory_retrieval.matches
        ],
        "fallback_reason": memory_retrieval.fallback_reason,
    }


def _required_schema_table_sources(
    *,
    conversation_messages: list[ChatMessage],
    memory_retrieval: QueryMemoryRetrievalResult,
    dialect: str,
) -> dict[str, tuple[str, ...]]:
    """Return schema tables that should be included from context or memory."""

    table_sources: dict[str, set[str]] = {}
    for table_name in _conversation_referenced_table_names(
        conversation_messages,
        dialect=dialect,
    ):
        table_sources.setdefault(table_name, set()).add("conversation")
    for table_name in _strong_memory_referenced_table_names(
        memory_retrieval,
        dialect=dialect,
    ):
        table_sources.setdefault(table_name, set()).add("memory")
    return {
        table_name: tuple(sorted(sources))
        for table_name, sources in table_sources.items()
    }


def _conversation_referenced_table_names(
    messages: list[ChatMessage],
    *,
    dialect: str,
) -> set[str]:
    """Extract previous assistant SQL table references for follow-up questions."""

    table_names: set[str] = set()
    for message in messages:
        metadata = message.metadata_json
        sql_generation = metadata.get("sql_generation")
        if not isinstance(sql_generation, dict):
            continue
        sql = sql_generation.get("sql")
        if not isinstance(sql, str):
            continue
        table_names.update(_referenced_table_names(sql, dialect))
    return table_names


def _strong_memory_referenced_table_names(
    memory_retrieval: QueryMemoryRetrievalResult,
    *,
    dialect: str,
) -> set[str]:
    """Extract table references from strong compatible approved memory SQL."""

    table_names: set[str] = set()
    for match in memory_retrieval.matches:
        if match.schema_hash_matches is False:
            continue
        if match.score < memory_retrieval.strong_similarity:
            continue
        table_names.update(_referenced_table_names(match.candidate.sql, dialect))
    return table_names


def serialize_conversation_context_metadata(
    conversation_context: list[dict[str, object]],
) -> dict[str, object]:
    """Serialize conversation-context usage metadata for assistant message storage."""

    return {
        "status": "used" if conversation_context else "empty",
        "message_count": len(conversation_context),
        "max_messages": DEFAULT_CONVERSATION_CONTEXT_MESSAGE_LIMIT,
    }
