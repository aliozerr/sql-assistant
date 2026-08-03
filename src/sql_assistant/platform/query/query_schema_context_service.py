"""Schema prompt-context selection and serialization.

Extracted from query_pipeline_service: turns discovered database schema and
routine metadata into bounded, trace-safe SQL-generation prompt context, and
runs the optional LLM schema-context selector preflight that narrows large
schemas before SQL generation.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import cast

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.json_extraction import extract_json_object_text
from sql_assistant.llm.providers import LLMChatRequest, LLMMessage
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseRoutineMetadata,
    DatabaseRoutinesMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
    build_table_lookup,
    qualified_foreign_key_target,
    qualified_table_name,
)
from sql_assistant.platform.models import DatabaseConnection, LLMProviderConnection
from sql_assistant.platform.query.prompt_context import sanitize_prompt_value
from sql_assistant.platform.query.prompt_security import harden_system_prompt
from sql_assistant.platform.query.query_llm_support import (
    LLMChatSender,
    _json_response_format_for_connection,
    _optional_float,
    _safe_llm_error_detail,
)
from sql_assistant.prompts import PromptName, render_prompt

FULL_SCHEMA_MAX_TABLES = 12
FULL_SCHEMA_MAX_COLUMNS = 160
MAX_SQL_GENERATION_SCHEMA_TABLES = 8
EXPANDED_SQL_GENERATION_SCHEMA_TABLES = 16
MAX_SQL_GENERATION_ROUTINES = 4


@dataclass(frozen=True)
class SchemaPromptContext:
    """Prompt-ready schema payload plus trace-safe selection metadata."""

    context: str
    metadata: dict[str, object]
    selected_tables: list[DatabaseTableMetadata]


@dataclass(frozen=True)
class SchemaContextSelectorResult:
    """LLM table-selection result for schema prompt context."""

    table_names: list[str]
    routine_names: list[str]
    confidence: float | None
    reason: str
    status: str
    fallback_reason: str | None = None


def strip_schema_sample_values(
    schema: DatabaseSchemaMetadata,
) -> DatabaseSchemaMetadata:
    """Return schema metadata with every database-derived sample value removed."""

    return DatabaseSchemaMetadata(
        tables=[
            replace(
                table,
                columns=[replace(column, sample_values=[]) for column in table.columns],
            )
            for table in schema.tables
        ]
    )


def serialize_schema_context(
    schema: DatabaseSchemaMetadata,
    *,
    question: str | None = None,
) -> str:
    """Serialize discovered table metadata for prompt context."""

    return build_schema_prompt_context(schema, question=question).context


def serialize_schema_hash_context(schema: DatabaseSchemaMetadata) -> str:
    """Serialize full schema metadata for stable schema hash fallback."""

    return json.dumps(
        {
            "tables": [
                {
                    "name": qualified_table_name(table),
                    "columns": [
                        {
                            "name": column.name,
                            "type": column.data_type,
                            "nullable": column.is_nullable,
                        }
                        for column in table.columns
                    ],
                    "primary_key_columns": list(table.primary_key_columns),
                    "foreign_keys": [
                        {
                            "columns": list(foreign_key.constrained_columns),
                            "referred_table": qualified_foreign_key_target(foreign_key),
                            "referred_columns": list(foreign_key.referred_columns),
                        }
                        for foreign_key in table.foreign_keys
                    ],
                }
                for table in schema.tables
            ],
        },
        sort_keys=True,
        separators=(",", ":"),
    )


def run_schema_context_selector(
    *,
    question: str,
    database_connection: DatabaseConnection,
    schema: DatabaseSchemaMetadata,
    routines: DatabaseRoutinesMetadata | None,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    timeout_seconds: float | None = None,
    send_llm_chat: LLMChatSender = send_chat_request,
) -> SchemaContextSelectorResult:
    """Select schema tables with an optional bounded LLM preflight."""

    if not settings.schema_context_selector_llm_enabled:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema context selector is disabled.",
            status="disabled",
        )
    if _schema_fits_full_prompt(schema):
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema fits full prompt context.",
            status="skipped",
            fallback_reason="small_schema",
        )
    resolved_timeout_seconds = (
        settings.schema_context_selector_timeout_seconds
        if timeout_seconds is None
        else timeout_seconds
    )
    if resolved_timeout_seconds <= 0:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema context selector skipped because its time budget expired.",
            status="fallback",
            fallback_reason="pipeline_timeout_budget",
        )
    prompt = render_prompt(
        PromptName.SCHEMA_CONTEXT_SELECTOR,
        {
            "question": question,
            "dialect": database_connection.provider_type.value,
            "schema_catalog": serialize_schema_catalog(schema, routines),
        },
    )
    try:
        result = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=[
                    LLMMessage(
                        role="system",
                        content=harden_system_prompt(
                            "Return only JSON selecting schema context names; "
                            "do not generate SQL."
                        ),
                    ),
                    LLMMessage(role="user", content=prompt),
                ],
                temperature=0,
                max_tokens=settings.schema_context_selector_max_tokens,
                timeout_seconds=resolved_timeout_seconds,
                response_format=_json_response_format_for_connection(
                    llm_connection,
                    settings,
                ),
            ),
        )
    except LLMClientError as error:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema context selector provider request failed.",
            status="fallback",
            fallback_reason=_safe_llm_error_detail(error),
        )
    try:
        selector_result = parse_schema_context_selector_response(
            result.content,
            schema=schema,
            routines=routines,
        )
    except ValueError as error:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=[],
            confidence=None,
            reason="Schema context selector returned an invalid response.",
            status="fallback",
            fallback_reason=str(error),
        )
    if not selector_result.table_names:
        return SchemaContextSelectorResult(
            table_names=[],
            routine_names=selector_result.routine_names,
            confidence=selector_result.confidence,
            reason=selector_result.reason,
            status="fallback",
            fallback_reason="no_tables_selected",
        )
    return selector_result


def parse_schema_context_selector_response(
    content: str,
    *,
    schema: DatabaseSchemaMetadata,
    routines: DatabaseRoutinesMetadata | None,
) -> SchemaContextSelectorResult:
    """Parse and validate the schema-context selector JSON response."""

    try:
        payload = json.loads(extract_json_object_text(content))
    except json.JSONDecodeError as error:
        raise ValueError("Selector response was not valid JSON.") from error
    if not isinstance(payload, dict):
        raise ValueError("Selector response JSON must be an object.")

    table_names = _selector_name_list(payload.get("table_names"), "table_names")
    routine_names = _selector_name_list(payload.get("routine_names"), "routine_names")
    known_table_names = {qualified_table_name(table) for table in schema.tables}
    unknown_table_names = sorted(set(table_names) - known_table_names)
    if unknown_table_names:
        raise ValueError(
            f"Selector returned unknown table names: {', '.join(unknown_table_names)}"
        )
    known_routine_names = {
        routine.name for routine in routines.routines
    } if routines is not None else set()
    unknown_routine_names = sorted(set(routine_names) - known_routine_names)
    if unknown_routine_names:
        raise ValueError(
            f"Selector returned unknown routine names: {', '.join(unknown_routine_names)}"
        )
    reason = payload.get("reason")
    return SchemaContextSelectorResult(
        table_names=table_names,
        routine_names=routine_names,
        confidence=_optional_float(payload.get("confidence")),
        reason=reason if isinstance(reason, str) and reason.strip() else "",
        status="used",
    )


def serialize_schema_context_selector_metadata(
    result: SchemaContextSelectorResult,
) -> dict[str, object]:
    """Serialize selector result for assistant message metadata."""

    return {
        "status": result.status,
        "selected_tables": result.table_names,
        "selected_routines": result.routine_names,
        "confidence": result.confidence,
        "reason": result.reason,
        "fallback_reason": result.fallback_reason,
    }


def serialize_schema_catalog(
    schema: DatabaseSchemaMetadata,
    routines: DatabaseRoutinesMetadata | None,
) -> str:
    """Serialize compact schema catalog for table selection preflight."""

    return json.dumps(
        {
            "tables": [
                {
                    "name": _sanitize_prompt_text(qualified_table_name(table)),
                    "column_count": len(table.columns),
                    "columns": [
                        _sanitize_prompt_text(column.name)
                        for column in table.columns[:12]
                    ],
                    "primary_key_columns": _sanitize_prompt_text_list(
                        table.primary_key_columns
                    ),
                    "foreign_key_tables": _foreign_key_target_names(table),
                }
                for table in schema.tables
            ],
            "routines": [
                {
                    "name": _sanitize_prompt_text(routine.name),
                    "type": _sanitize_prompt_text(routine.routine_type),
                }
                for routine in (routines.routines if routines is not None else [])
            ][:MAX_SQL_GENERATION_ROUTINES],
        },
        sort_keys=True,
    )


def build_schema_prompt_context(
    schema: DatabaseSchemaMetadata,
    *,
    question: str | None = None,
    expanded: bool = False,
    selected_table_names: Sequence[str] | None = None,
    required_table_sources: Mapping[str, Sequence[str]] | None = None,
) -> SchemaPromptContext:
    """Build prompt schema context with trace-safe selection metadata."""

    required_table_sources = required_table_sources or {}
    selector_used = selected_table_names is not None and not expanded
    if selected_table_names is not None and not expanded:
        selected_tables, mode, confidence = _select_schema_tables_by_names(
            schema,
            selected_table_names,
        )
    else:
        selected_tables, mode, confidence = _select_schema_tables_for_prompt(
            schema,
            question,
            expanded=expanded,
        )
    table_limit = (
        EXPANDED_SQL_GENERATION_SCHEMA_TABLES
        if expanded
        else len(schema.tables)
        if mode == "full"
        else MAX_SQL_GENERATION_SCHEMA_TABLES
    )
    selected_tables, added_sources = _include_required_schema_tables(
        schema,
        selected_tables,
        required_table_sources,
        table_limit=table_limit,
    )
    tables = [
        {
            "name": _sanitize_prompt_text(qualified_table_name(table)),
            "columns": [
                {
                    "name": _sanitize_prompt_text(column.name),
                    "type": _sanitize_prompt_text(column.data_type),
                    "nullable": column.is_nullable,
                    # Example values for low-cardinality columns, so the model uses
                    # the real domain (e.g. a flag's 0/1) instead of guessing codes.
                    **(
                        {"example_values": _sanitize_prompt_text_list(column.sample_values)}
                        if column.sample_values
                        else {}
                    ),
                }
                for column in table.columns
            ],
            "primary_key_columns": _sanitize_prompt_text_list(table.primary_key_columns),
            "foreign_keys": [
                {
                    "columns": _sanitize_prompt_text_list(foreign_key.constrained_columns),
                    "referred_table": _sanitize_prompt_text_or_none(
                        qualified_foreign_key_target(foreign_key)
                    ),
                    "referred_columns": _sanitize_prompt_text_list(
                        foreign_key.referred_columns
                    ),
                }
                for foreign_key in table.foreign_keys
            ],
        }
        for table in selected_tables
    ]
    selected_table_names = [qualified_table_name(table) for table in selected_tables]
    omitted_table_count = max(len(schema.tables) - len(selected_tables), 0)
    selection_sources = ["question"] if mode != "full" else ["full_schema"]
    if selector_used:
        selection_sources.append("llm_selector")
    selection_sources.extend(added_sources)
    selection_sources = sorted(set(selection_sources))
    selection = {
        "mode": mode,
        "table_count": len(selected_tables),
        "total_table_count": len(schema.tables),
        "selected_tables": selected_table_names,
        "omitted_table_count": omitted_table_count,
        "available_table_count": len(schema.tables),
        "omitted_detailed_table_count": omitted_table_count,
        "selection_confidence": confidence,
        "selection_sources": selection_sources,
    }
    payload = {
        "selection": selection,
        "available_tables": [
            {
                "name": _sanitize_prompt_text(qualified_table_name(table)),
                "column_count": len(table.columns),
                "columns": _compact_available_columns(table),
                "primary_key_columns": _sanitize_prompt_text_list(table.primary_key_columns),
                "foreign_key_tables": _foreign_key_target_names(table),
            }
            for table in schema.tables
        ],
        "tables": tables,
    }
    return SchemaPromptContext(
        context=json.dumps(payload, sort_keys=True, separators=(",", ":")),
        metadata=selection,
        selected_tables=selected_tables,
    )


def serialize_routine_context(
    routines: DatabaseRoutinesMetadata | None,
    *,
    question: str | None = None,
) -> str:
    """Serialize discovered routine metadata for prompt context."""

    if routines is None:
        return "none"
    selected_routines = _select_routines_for_prompt(routines, question)
    if not selected_routines:
        return "none"
    routine_payload = [
        {
            "schema": _sanitize_prompt_text_or_none(routine.schema_name),
            "name": _sanitize_prompt_text(routine.name),
            "type": _sanitize_prompt_text(routine.routine_type),
            "return_type": _sanitize_prompt_text_or_none(routine.return_type),
            "parameters": [
                {
                    "name": _sanitize_prompt_text_or_none(parameter.name),
                    "type": _sanitize_prompt_text_or_none(parameter.data_type),
                    "mode": _sanitize_prompt_text_or_none(parameter.mode),
                }
                for parameter in routine.parameters
            ],
        }
        for routine in selected_routines
    ]
    return json.dumps(
        {
            "selection": {
                "mode": "filtered"
                if len(selected_routines) < len(routines.routines)
                else "full",
                "routine_count": len(selected_routines),
                "total_routine_count": len(routines.routines),
            },
            "routines": routine_payload,
        },
        sort_keys=True,
    )


def _sanitize_prompt_text(value: str) -> str:
    """Return a bounded string for prompt metadata payloads."""

    return cast(str, sanitize_prompt_value(value))


def _sanitize_prompt_text_or_none(value: str | None) -> str | None:
    """Return a bounded optional string for prompt metadata payloads."""

    if value is None:
        return None
    return _sanitize_prompt_text(value)


def _sanitize_prompt_text_list(values: Sequence[str]) -> list[str]:
    """Return bounded strings for prompt metadata list payloads."""

    return [_sanitize_prompt_text(value) for value in values]


def _foreign_key_target_names(table: DatabaseTableMetadata) -> list[str]:
    """Return the addressable names of a table's foreign key targets."""

    return sorted(
        {
            _sanitize_prompt_text(target)
            for foreign_key in table.foreign_keys
            if (target := qualified_foreign_key_target(foreign_key)) is not None
        }
    )


def _compact_available_columns(table: DatabaseTableMetadata) -> list[str]:
    """Return compact column catalog entries for global schema awareness."""

    return [
        f"{_sanitize_prompt_text(column.name)}:{_column_type_family(column.data_type)}"
        for column in table.columns
    ]


def _select_schema_tables_for_prompt(
    schema: DatabaseSchemaMetadata,
    question: str | None,
    *,
    expanded: bool = False,
) -> tuple[list[DatabaseTableMetadata], str, float]:
    if _schema_fits_full_prompt(schema):
        return schema.tables, "full", 1.0

    table_limit = (
        EXPANDED_SQL_GENERATION_SCHEMA_TABLES
        if expanded
        else MAX_SQL_GENERATION_SCHEMA_TABLES
    )
    return _select_schema_tables_for_prompt_with_limit(
        schema,
        question,
        table_limit=table_limit,
        mode="expanded_retry" if expanded else "deterministic_filtered",
    )


def _include_required_schema_tables(
    schema: DatabaseSchemaMetadata,
    selected_tables: list[DatabaseTableMetadata],
    required_table_sources: Mapping[str, Sequence[str]],
    *,
    table_limit: int,
) -> tuple[list[DatabaseTableMetadata], list[str]]:
    """Add conversation or memory tables to selected schema context."""

    if not required_table_sources:
        return selected_tables, []

    # Conversation and memory sources name tables the way their SQL did, which
    # may or may not include the schema; resolve each through the lookup so both
    # forms land on the table's addressable name.
    table_lookup = build_table_lookup(schema.tables)
    schema_table_names = {qualified_table_name(table) for table in schema.tables}
    required_sources_by_name: dict[str, set[str]] = {}
    for table_name, sources in required_table_sources.items():
        table = table_lookup.get(table_name.casefold())
        if table is None:
            continue
        required_sources_by_name.setdefault(qualified_table_name(table), set()).update(sources)
    required_names = set(required_sources_by_name)
    if not required_names:
        return selected_tables, []

    selected_names = {qualified_table_name(table) for table in selected_tables}
    selected_names.update(required_names)
    neighbor_names: set[str] = set()
    added_sources = {
        source for sources in required_sources_by_name.values() for source in sources
    }
    for table in schema.tables:
        table_name = qualified_table_name(table)
        foreign_key_targets = {
            target
            for foreign_key in table.foreign_keys
            if (target := qualified_foreign_key_target(foreign_key)) is not None
        }
        if table_name in required_names:
            for neighbor_name in foreign_key_targets & schema_table_names:
                selected_names.add(neighbor_name)
                neighbor_names.add(neighbor_name)
                added_sources.add("fk_neighbor")
        if foreign_key_targets & required_names:
            selected_names.add(table_name)
            neighbor_names.add(table_name)
            added_sources.add("fk_neighbor")

    ordered_tables: list[DatabaseTableMetadata] = []
    existing_names: set[str] = set()
    priority_groups = (
        required_names,
        neighbor_names,
        {
            qualified_table_name(table)
            for table in selected_tables
            if qualified_table_name(table) in selected_names
        },
        selected_names,
    )
    for priority_names in priority_groups:
        for table in schema.tables:
            table_name = qualified_table_name(table)
            if table_name not in priority_names or table_name in existing_names:
                continue
            ordered_tables.append(table)
            existing_names.add(table_name)
            if len(ordered_tables) >= table_limit:
                return ordered_tables, sorted(added_sources)
    return ordered_tables[:table_limit], sorted(added_sources)


def _select_schema_tables_by_names(
    schema: DatabaseSchemaMetadata,
    selected_table_names: Sequence[str],
) -> tuple[list[DatabaseTableMetadata], str, float]:
    requested_table_names = set(selected_table_names)
    selected_table_names_with_neighbors = set(requested_table_names)
    for table in schema.tables:
        foreign_key_targets = {
            target
            for foreign_key in table.foreign_keys
            if (target := qualified_foreign_key_target(foreign_key)) is not None
        }
        if qualified_table_name(table) in requested_table_names:
            selected_table_names_with_neighbors.update(foreign_key_targets)
        if foreign_key_targets & requested_table_names:
            selected_table_names_with_neighbors.add(qualified_table_name(table))
    selected_tables = [
        table
        for table in schema.tables
        if qualified_table_name(table) in selected_table_names_with_neighbors
    ][:MAX_SQL_GENERATION_SCHEMA_TABLES]
    if not selected_tables:
        return _select_schema_tables_for_prompt_with_limit(
            schema,
            None,
            table_limit=MAX_SQL_GENERATION_SCHEMA_TABLES,
            mode="deterministic_filtered",
        )
    return selected_tables, "llm_selected", 1.0


def _select_schema_tables_for_prompt_with_limit(
    schema: DatabaseSchemaMetadata,
    question: str | None,
    *,
    table_limit: int,
    mode: str,
) -> tuple[list[DatabaseTableMetadata], str, float]:
    if not question:
        return schema.tables[:table_limit], mode, 0.0

    question_terms = _prompt_selection_terms(question)
    if not question_terms:
        return schema.tables[:table_limit], mode, 0.0

    table_scores = {
        qualified_table_name(table): _table_prompt_score(table, question_terms)
        for table in schema.tables
    }
    matched_table_names = {
        table_name for table_name, score in table_scores.items() if score > 0
    }
    if not matched_table_names:
        return schema.tables[:table_limit], mode, 0.0

    selected_table_names = set(matched_table_names)
    for table in schema.tables:
        foreign_key_targets = {
            target
            for foreign_key in table.foreign_keys
            if (target := qualified_foreign_key_target(foreign_key)) is not None
        }
        if qualified_table_name(table) in matched_table_names:
            selected_table_names.update(foreign_key_targets)
        if foreign_key_targets & matched_table_names:
            selected_table_names.add(qualified_table_name(table))

    ranked_tables = sorted(
        schema.tables,
        key=lambda table: (
            qualified_table_name(table) not in selected_table_names,
            -table_scores.get(qualified_table_name(table), 0),
            qualified_table_name(table),
        ),
    )
    selected_tables = [
        table
        for table in ranked_tables
        if qualified_table_name(table) in selected_table_names
    ][:table_limit]
    if not selected_tables:
        return schema.tables[:table_limit], mode, 0.0
    confidence = min(
        1.0,
        max(table_scores.get(qualified_table_name(table), 0) for table in selected_tables) / 3,
    )
    return selected_tables, mode, round(confidence, 4)


def _schema_fits_full_prompt(schema: DatabaseSchemaMetadata) -> bool:
    return (
        len(schema.tables) <= FULL_SCHEMA_MAX_TABLES
        and _schema_column_count(schema) <= FULL_SCHEMA_MAX_COLUMNS
    )


def _schema_column_count(schema: DatabaseSchemaMetadata) -> int:
    return sum(len(table.columns) for table in schema.tables)


def _column_type_family(data_type: str) -> str:
    """Return a compact type family for global schema catalog prompts."""

    normalized_type = data_type.casefold()
    numeric_terms = ("int", "decimal", "numeric", "real", "float", "double", "money")
    if any(term in normalized_type for term in numeric_terms):
        return "numeric"
    if any(term in normalized_type for term in ("date", "time", "year")):
        return "temporal"
    if any(term in normalized_type for term in ("bool", "bit")):
        return "boolean"
    if any(term in normalized_type for term in ("char", "text", "uuid", "json", "xml")):
        return "text"
    return "other"


def _select_routines_for_prompt(
    routines: DatabaseRoutinesMetadata,
    question: str | None,
) -> list[DatabaseRoutineMetadata]:
    if not question:
        return routines.routines[:MAX_SQL_GENERATION_ROUTINES]

    question_terms = _prompt_selection_terms(question)
    if not question_terms:
        return routines.routines[:MAX_SQL_GENERATION_ROUTINES]

    scored_routines = [
        (routine, _routine_prompt_score(routine, question_terms))
        for routine in routines.routines
    ]
    matched_routines = [
        (routine, score) for routine, score in scored_routines if score > 0
    ]
    if not matched_routines:
        return []

    return [
        routine
        for routine, _score in sorted(
            matched_routines,
            key=lambda item: (-item[1], item[0].name),
        )[:MAX_SQL_GENERATION_ROUTINES]
    ]


def _table_prompt_score(
    table: DatabaseTableMetadata,
    question_terms: set[str],
) -> int:
    score = _identifier_prompt_score(table.name, question_terms) * 3
    if table.schema_name:
        # A schema name is a weak subject-area hint ("sales figures" should
        # prefer sales.* over the same table name elsewhere), so it scores like
        # a column rather than like the table name itself.
        score += _identifier_prompt_score(table.schema_name, question_terms)
    for column in table.columns:
        score += _identifier_prompt_score(column.name, question_terms)
    return score


def _routine_prompt_score(
    routine: DatabaseRoutineMetadata,
    question_terms: set[str],
) -> int:
    score = _identifier_prompt_score(routine.name, question_terms) * 3
    if routine.return_type:
        score += _identifier_prompt_score(routine.return_type, question_terms)
    for parameter in routine.parameters:
        if parameter.name:
            score += _identifier_prompt_score(parameter.name, question_terms)
        if parameter.data_type:
            score += _identifier_prompt_score(parameter.data_type, question_terms)
    return score


def _identifier_prompt_score(identifier: str, question_terms: set[str]) -> int:
    identifier_terms = _prompt_selection_terms(identifier)
    score = 0
    for question_term in question_terms:
        if len(question_term) < 3:
            continue
        if any(
            question_term in identifier_term or identifier_term in question_term
            for identifier_term in identifier_terms
            if len(identifier_term) >= 3
        ):
            score += 1
    return score


def _prompt_selection_terms(value: str) -> set[str]:
    normalized_value = value.casefold().replace("_", " ")
    return {
        term
        for term in re.split(r"[^a-z0-9]+", normalized_value)
        if len(term) >= 3
    }


def _selector_name_list(value: object, field_name: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"Selector field '{field_name}' must be an array.")
    names: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError(f"Selector field '{field_name}' must contain strings.")
        names.append(item.strip())
    return names
