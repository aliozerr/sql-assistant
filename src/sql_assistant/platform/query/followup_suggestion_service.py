"""Optional follow-up question suggestions rendered after a successful answer.

Modeled on the other optional LLM stages (``llm_judge_service``,
``visualization_service``): the suggester is advisory only, is gated behind a
settings flag, and must never fail or slow down the pipeline on a provider or
parsing error — any failure degrades to an ``error``/``skipped`` metadata
object instead of raising.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace

from sql_assistant.core.config import Settings
from sql_assistant.llm.client import LLMClientError, send_chat_request
from sql_assistant.llm.json_extraction import extract_json_object_text
from sql_assistant.llm.providers import (
    LLMChatRequest,
    LLMChatResult,
    LLMMessage,
    LLMUsageMetadata,
)
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    build_table_lookup,
    qualified_table_name,
)
from sql_assistant.platform.models import LLMProviderConnection
from sql_assistant.platform.query.prompt_security import harden_system_prompt
from sql_assistant.platform.query.query_sql_analysis import _referenced_table_names
from sql_assistant.prompts import PromptName, render_prompt

ALLOWED_FOLLOWUP_SUGGESTION_STATUSES = {"ok", "skipped", "error"}
FOLLOWUP_SUGGESTION_SYSTEM_PROMPT = harden_system_prompt(
    "You are a strict JSON follow-up question suggester. Return exactly one JSON object."
)
MIN_FOLLOWUP_SUGGESTIONS = 2
MAX_FOLLOWUP_SUGGESTIONS = 3
MAX_FOLLOWUP_SUGGESTION_LENGTH = 160
MAX_FOLLOWUP_SUGGESTION_COLUMNS = 40
# Schema-grounding bounds: keep the injected "available tables and columns" block
# small so the prompt stays bounded even for wide schemas.
MAX_FOLLOWUP_SCHEMA_TABLES = 12
MAX_FOLLOWUP_SCHEMA_COLUMNS_PER_TABLE = 40

# Identifier-like tokens the deterministic post-filter inspects. These target
# technical identifiers (snake_case, camelCase, quoted names) that the model
# should never emit unless they name a real schema table/column; plain
# natural-language words are intentionally left alone so real questions survive.
_SNAKE_CASE_IDENTIFIER = re.compile(r"[A-Za-z]+(?:_[A-Za-z][A-Za-z0-9]*)+")
_CAMEL_CASE_IDENTIFIER = re.compile(r"[a-z][a-z0-9]*[A-Z][A-Za-z0-9]*")
_QUOTED_IDENTIFIER = re.compile(r'"([A-Za-z_][A-Za-z0-9_]*)"|`([A-Za-z_][A-Za-z0-9_]*)`')


FollowupSuggestionChatSender = Callable[
    [LLMProviderConnection, Settings, LLMChatRequest],
    LLMChatResult,
]


@dataclass(frozen=True)
class FollowupSchemaTable:
    """A table the executed SQL touched plus its (bounded) column list.

    Injected into the prompt so the model only proposes follow-ups answerable
    with real columns, and consumed by the deterministic post-filter as the set
    of identifiers a suggestion is allowed to reference.
    """

    name: str
    columns: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FollowupSuggestionContext:
    """Bounded, secretless context used to suggest follow-up questions."""

    question: str
    sql_summary: str
    columns: list[str]
    row_count: int
    row_limit: int | None = None
    # Tables (with columns) the executed SQL referenced. Empty when the schema
    # is unavailable or the SQL could not be resolved, in which case the
    # deterministic post-filter stays inactive to avoid dropping valid
    # suggestions.
    schema_tables: list[FollowupSchemaTable] = field(default_factory=list)


@dataclass(frozen=True)
class FollowupSuggestionResult:
    """Structured, secretless follow-up suggestion metadata."""

    status: str
    suggestions: list[str] = field(default_factory=list)
    reason: str | None = None
    usage: LLMUsageMetadata | None = None
    provider_error_code: str | None = None
    # True once a provider request was actually sent (success or failure), so
    # callers can decide whether to record a usage event without relying on
    # ``usage`` being present (some providers omit token usage in the response).
    attempted: bool = False
    # Number of otherwise-usable suggestions the deterministic schema post-filter
    # dropped for referencing identifiers absent from the schema context. Recorded
    # in the stage metadata for observability.
    filtered_count: int = 0


def run_followup_suggestions(
    *,
    context: FollowupSuggestionContext,
    llm_connection: LLMProviderConnection,
    settings: Settings,
    timeout_seconds: float | None = None,
    send_llm_chat: FollowupSuggestionChatSender = send_chat_request,
) -> FollowupSuggestionResult:
    """Run the optional follow-up suggester without ever failing the pipeline."""

    if not settings.followup_suggestions_llm_enabled:
        return FollowupSuggestionResult(
            status="skipped",
            reason="Follow-up suggestions are disabled.",
        )
    resolved_timeout_seconds = (
        settings.followup_suggestions_timeout_seconds
        if timeout_seconds is None
        else timeout_seconds
    )
    if resolved_timeout_seconds <= 0:
        return FollowupSuggestionResult(
            status="skipped",
            reason="Follow-up suggestions skipped because their time budget expired.",
        )

    prompt = render_followup_suggestions_prompt(context)
    try:
        response = send_llm_chat(
            llm_connection,
            settings,
            LLMChatRequest(
                model="",
                messages=[
                    LLMMessage(role="system", content=FOLLOWUP_SUGGESTION_SYSTEM_PROMPT),
                    LLMMessage(role="user", content=prompt),
                ],
                temperature=0,
                response_format="json",
                max_tokens=settings.followup_suggestions_max_tokens,
                timeout_seconds=resolved_timeout_seconds,
                seed=settings.llm_request_seed,
                top_p=settings.llm_request_top_p,
            ),
        )
    except LLMClientError as error:
        return replace(
            _error_result(
                "Follow-up suggestion provider request failed.",
                provider_error_code=error.__class__.__name__,
            ),
            attempted=True,
        )

    return replace(
        parse_followup_suggestions_response(
            response.content,
            schema_tables=context.schema_tables,
            result_columns=context.columns,
        ),
        usage=response.usage,
        attempted=True,
    )


def skipped_followup_suggestions(reason: str) -> FollowupSuggestionResult:
    """Build skipped follow-up suggestion metadata for pipeline paths that skip it.

    Used when an earlier pipeline stage already failed (e.g. answer synthesis),
    so no additional provider call is worth making.
    """

    return FollowupSuggestionResult(status="skipped", reason=reason)


def render_followup_suggestions_prompt(context: FollowupSuggestionContext) -> str:
    """Render the follow-up suggestion prompt with bounded, secretless context."""

    return render_prompt(
        PromptName.FOLLOWUP_SUGGESTIONS,
        {
            "question": context.question,
            "sql_summary": context.sql_summary,
            "schema_context": _render_schema_context(context.schema_tables),
            "result_profile": _json_dump(
                {
                    "columns": _bounded_columns(context.columns),
                    "row_count": context.row_count,
                    "row_limit": context.row_limit,
                }
            ),
        },
    )


def parse_followup_suggestions_response(
    response_text: str,
    *,
    schema_tables: Sequence[FollowupSchemaTable] = (),
    result_columns: Sequence[str] = (),
) -> FollowupSuggestionResult:
    """Parse, validate, and schema-filter a follow-up suggestion JSON response.

    When ``schema_tables`` is provided the deterministic post-filter drops any
    suggestion that references an identifier-like token (snake_case, camelCase,
    or quoted) absent from the schema/result identifiers. If fewer than
    ``MIN_FOLLOWUP_SUGGESTIONS`` survive, the stage degrades to ``error`` rather
    than surfacing a single lonely chip.
    """

    try:
        payload = json.loads(extract_json_object_text(response_text))
    except json.JSONDecodeError:
        return _error_result("Follow-up suggestion response was not valid JSON.")

    if not isinstance(payload, dict):
        return _error_result("Follow-up suggestion response was not a JSON object.")

    validation_error = _validate_followup_payload(payload)
    if validation_error is not None:
        return _error_result(validation_error)

    suggestions = _normalize_suggestions(payload["suggestions"])
    if len(suggestions) < MIN_FOLLOWUP_SUGGESTIONS:
        return _error_result(
            "Follow-up suggestion response had too few usable suggestions."
        )

    grounded_suggestions, filtered_count = _filter_hallucinated_suggestions(
        suggestions,
        schema_tables=schema_tables,
        result_columns=result_columns,
    )
    if len(grounded_suggestions) < MIN_FOLLOWUP_SUGGESTIONS:
        return replace(
            _error_result(
                "Follow-up suggestions were dropped for referencing tables or "
                "columns absent from the database schema."
            ),
            filtered_count=filtered_count,
        )

    return FollowupSuggestionResult(
        status="ok",
        suggestions=grounded_suggestions,
        filtered_count=filtered_count,
    )


def serialize_followup_suggestion_metadata(
    result: FollowupSuggestionResult,
) -> dict[str, object]:
    """Serialize follow-up suggestion metadata for assistant message storage."""

    metadata: dict[str, object] = {
        "status": result.status,
        "suggestions": result.suggestions,
    }
    if result.filtered_count:
        metadata["filtered_count"] = result.filtered_count
    return metadata


def _validate_followup_payload(payload: dict[str, object]) -> str | None:
    expected_keys = {"suggestions"}
    payload_keys = set(payload)
    missing_keys = sorted(expected_keys - payload_keys)
    if missing_keys:
        return (
            "Follow-up suggestion response was missing required fields: "
            f"{', '.join(missing_keys)}."
        )
    extra_keys = sorted(payload_keys - expected_keys)
    if extra_keys:
        return (
            "Follow-up suggestion response included unsupported fields: "
            f"{', '.join(extra_keys)}."
        )

    suggestions = payload["suggestions"]
    if not isinstance(suggestions, list) or not suggestions:
        return "Follow-up suggestion response suggestions must be a non-empty array."
    if any(not isinstance(item, str) for item in suggestions):
        return "Follow-up suggestion response suggestions must be an array of strings."

    return None


def _normalize_suggestions(value: object) -> list[str]:
    """Trim, drop unsafe/duplicate entries, and cap suggestions at 3."""

    if not isinstance(value, list):
        return []
    normalized: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str):
            continue
        trimmed = _bounded_text(item.strip(), MAX_FOLLOWUP_SUGGESTION_LENGTH)
        if not trimmed or _contains_unsafe_text(trimmed):
            continue
        dedupe_key = trimmed.casefold()
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        normalized.append(trimmed)
        if len(normalized) >= MAX_FOLLOWUP_SUGGESTIONS:
            break
    return normalized


def _bounded_columns(columns: list[str]) -> list[str]:
    seen_columns: set[str] = set()
    bounded_columns: list[str] = []
    for raw_column in columns:
        column = str(raw_column)
        if column in seen_columns:
            continue
        seen_columns.add(column)
        bounded_columns.append(column)
        if len(bounded_columns) >= MAX_FOLLOWUP_SUGGESTION_COLUMNS:
            break
    return bounded_columns


def build_followup_schema_tables(
    *,
    sql: str,
    schema: DatabaseSchemaMetadata | None,
    dialect: str,
) -> list[FollowupSchemaTable]:
    """Resolve the executed SQL's touched tables and their bounded column lists.

    Reuses ``query_sql_analysis`` to find the tables the statement references and
    fetches their full column lists from the loaded schema metadata. When no
    referenced table matches the schema (e.g. an unparseable statement or a
    CTE-only query), falls back to the full schema so the model and the
    post-filter still reason over real identifiers rather than nothing. Returns
    an empty list when no schema is available, which keeps the post-filter
    inactive.
    """

    if schema is None or not schema.tables:
        return []

    tables_by_casefold: dict[str, tuple[str, list[str]]] = {}
    order: list[str] = []
    for table in schema.tables:
        # Keyed by the addressable name, so two same-named tables in different
        # schemas are grounded as the two distinct tables they are.
        casefolded = qualified_table_name(table).casefold()
        if not casefolded or casefolded in tables_by_casefold:
            continue
        tables_by_casefold[casefolded] = (
            qualified_table_name(table),
            _bounded_schema_columns(table.columns),
        )
        order.append(casefolded)

    # A statement may address a table with or without its schema; resolve each
    # reference through the schema lookup before matching.
    table_lookup = build_table_lookup(schema.tables)
    referenced = {
        qualified_table_name(matched_table).casefold()
        for name in _referenced_table_names(sql, dialect)
        if (matched_table := table_lookup.get(name.casefold())) is not None
    }
    matched_order = [casefolded for casefolded in order if casefolded in referenced]
    selected_order = matched_order or order

    return [
        FollowupSchemaTable(
            name=tables_by_casefold[casefolded][0],
            columns=tables_by_casefold[casefolded][1],
        )
        for casefolded in selected_order[:MAX_FOLLOWUP_SCHEMA_TABLES]
    ]


def _bounded_schema_columns(columns: list[DatabaseColumnMetadata]) -> list[str]:
    seen_columns: set[str] = set()
    bounded_columns: list[str] = []
    for column in columns:
        name = column.name
        if not name or name in seen_columns:
            continue
        seen_columns.add(name)
        bounded_columns.append(name)
        if len(bounded_columns) >= MAX_FOLLOWUP_SCHEMA_COLUMNS_PER_TABLE:
            break
    return bounded_columns


def _render_schema_context(schema_tables: Sequence[FollowupSchemaTable]) -> str:
    """Render the compact "available tables and columns" block for the prompt."""

    if not schema_tables:
        return (
            "(schema unavailable — do not reference any specific table or column "
            "names; keep suggestions general)"
        )
    lines: list[str] = []
    for table in schema_tables:
        columns = ", ".join(table.columns) if table.columns else "(no columns)"
        lines.append(f"- {table.name}: {columns}")
    return "\n".join(lines)


def _filter_hallucinated_suggestions(
    suggestions: list[str],
    *,
    schema_tables: Sequence[FollowupSchemaTable],
    result_columns: Sequence[str],
) -> tuple[list[str], int]:
    """Drop suggestions referencing identifier-like tokens absent from the schema.

    Conservative by design: the filter is inactive without schema grounding, and
    only technical identifier tokens (snake_case, camelCase, quoted) are checked
    — natural-language words that happen to match nothing are never dropped. Real
    result-set column names are treated as known so query aliases are not
    mistaken for hallucinations.
    """

    if not schema_tables:
        return list(suggestions), 0

    known_casefold, known_squashed = _known_identifier_forms(schema_tables, result_columns)
    kept: list[str] = []
    filtered_count = 0
    for suggestion in suggestions:
        if _has_unknown_identifier(suggestion, known_casefold, known_squashed):
            filtered_count += 1
            continue
        kept.append(suggestion)
    return kept, filtered_count


def _known_identifier_forms(
    schema_tables: Sequence[FollowupSchemaTable],
    result_columns: Sequence[str],
) -> tuple[set[str], set[str]]:
    """Return (casefolded, underscore-squashed) forms of all known identifiers.

    The squashed form (underscores stripped) lets a camelCase reference such as
    ``filmId`` match the schema's ``film_id`` so real columns styled differently
    are not treated as hallucinations.
    """

    casefolded: set[str] = set()
    squashed: set[str] = set()

    def _add(name: str) -> None:
        folded = name.casefold()
        if not folded:
            return
        casefolded.add(folded)
        squashed.add(folded.replace("_", ""))

    for table in schema_tables:
        # A schema-qualified table is known both whole and by its parts, so a
        # suggestion may name it "sales.customer" or just "customer".
        _add(table.name)
        for part in table.name.split("."):
            _add(part)
        for column in table.columns:
            _add(column)
    for column in result_columns:
        _add(str(column))
    return casefolded, squashed


def _identifier_like_tokens(text: str) -> set[str]:
    """Extract technical identifier tokens from a suggestion string."""

    tokens: set[str] = set()
    tokens.update(_SNAKE_CASE_IDENTIFIER.findall(text))
    tokens.update(_CAMEL_CASE_IDENTIFIER.findall(text))
    for match in _QUOTED_IDENTIFIER.finditer(text):
        inner = match.group(1) or match.group(2)
        if inner:
            tokens.add(inner)
    return tokens


def _has_unknown_identifier(
    text: str,
    known_casefold: set[str],
    known_squashed: set[str],
) -> bool:
    for token in _identifier_like_tokens(text):
        folded = token.casefold()
        if folded in known_casefold:
            continue
        if folded.replace("_", "") in known_squashed:
            continue
        return True
    return False


def _json_dump(value: object) -> str:
    return json.dumps(value, sort_keys=True)


def _bounded_text(value: str, max_length: int) -> str:
    if len(value) <= max_length:
        return value
    return value[: max(max_length - 3, 0)].rstrip() + "..."


def _contains_unsafe_text(value: str) -> bool:
    lowered_value = value.lower()
    unsafe_patterns = (
        "<script",
        "</script",
        "javascript:",
        "function(",
        "=>",
        "document.",
        "window.",
        "<iframe",
        "<svg",
    )
    return any(pattern in lowered_value for pattern in unsafe_patterns)


def _error_result(
    summary: str,
    *,
    provider_error_code: str | None = None,
) -> FollowupSuggestionResult:
    return FollowupSuggestionResult(
        status="error",
        suggestions=[],
        reason=summary,
        provider_error_code=provider_error_code,
    )
