"""Run the text-to-SQL evaluation against the real pipeline.

For each case the runner drives the full ``run_sql_pipeline_skeleton`` (so the
measured latency/tokens/memory reflect the real product), then grades execution
accuracy by re-running both the model's generated SQL and the case's canonical
SQL against the connected database with a high, equal row limit and comparing
the two result sets. Each case is repeated to surface model non-determinism.

The runner records LLM usage events into the provided session but never commits;
the caller is expected to roll the session back so an evaluation run does not
pollute the workspace's real usage metrics.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.evaluation.dataset import (
    Difficulty,
    ExpectedOutcome,
    Text2SqlCase,
    Text2SqlDataset,
)
from sql_assistant.evaluation.query_profile import QueryProfile, profile_query
from sql_assistant.evaluation.result_comparison import compare_results
from sql_assistant.llm.client import send_chat_request
from sql_assistant.platform.metadata.schema_snapshot_service import (
    hash_schema_json,
    load_database_schema_snapshot_or_live,
    serialize_database_schema_metadata,
)
from sql_assistant.platform.models import (
    DatabaseConnection,
    LLMProviderConnection,
    QueryMemoryCandidate,
    QueryMemoryCandidateStatus,
    UsageEvent,
)
from sql_assistant.platform.query.answer_synthesis_service import (
    ANSWER_SYNTHESIS_SYSTEM_PROMPT,
)
from sql_assistant.platform.query.followup_suggestion_service import (
    FOLLOWUP_SUGGESTION_SYSTEM_PROMPT,
)
from sql_assistant.platform.query.governed_query_service import (
    GovernedQueryGateError,
    execute_governed_readonly_query,
)
from sql_assistant.platform.query.llm_judge_service import LLM_JUDGE_SYSTEM_PROMPT
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    execute_readonly_query,
)
from sql_assistant.platform.query.query_llm_support import LLMChatSender
from sql_assistant.platform.query.query_pipeline_service import (
    SQL_GENERATION_SYSTEM_PROMPT,
    SQL_REPAIR_SYSTEM_PROMPT,
    run_sql_pipeline_skeleton,
)
from sql_assistant.platform.query.query_sql_analysis import get_sqlglot_dialect
from sql_assistant.platform.query.visualization_service import (
    VISUALIZATION_PLANNER_SYSTEM_PROMPT,
)
from sql_assistant.prompts import PromptName, load_prompt

EVAL_ROW_LIMIT = 5000
EVAL_TIMEOUT_SECONDS = 30
DEFAULT_REPEATS = 3
# Rows of each result kept for the proof report (gold vs. model side by side).
PROOF_PREVIEW_ROWS = 5

# An optional sink for the full per-case trace (gold + model SQL and their *full*
# result rows), streamed out so callers can persist it without bloating memory.
CaseTraceSink = Callable[["dict[str, object]"], None]


class EvaluationMemoryMode(StrEnum):
    """Whether benchmark prompts may use the workspace's approved memories."""

    ISOLATED = "isolated"
    WORKSPACE = "workspace"


class EvaluationCompatibilityError(ValueError):
    """Raised before provider use when a dataset does not match its database."""


class CaseOutcome(StrEnum):
    """Outcome of a single evaluation attempt."""

    PASS = "pass"
    WRONG_RESULT = "wrong_result"
    NO_SQL = "no_sql"
    INVALID_SQL = "invalid_sql"
    EXEC_ERROR = "exec_error"
    GROUND_TRUTH_ERROR = "ground_truth_error"
    PIPELINE_ERROR = "pipeline_error"


@dataclass(frozen=True)
class CaseAttempt:
    """Metrics, efficiency profile and proof data for one run of one case."""

    outcome: CaseOutcome
    latency_ms: int
    execution_ms: int | None
    total_tokens: int | None
    memory_matched: bool
    memory_top_score: float | None
    repaired: bool
    validation_passed: bool | None
    detail: str
    # Proof + efficiency (populated once the SQL has run; defaults keep older
    # call sites and tests that build attempts directly working).
    generated_sql: str | None = None
    gold_execution_ms: int | None = None
    gold_row_count: int | None = None
    model_row_count: int | None = None
    gold_result_preview: tuple[dict[str, object], ...] = ()
    model_result_preview: tuple[dict[str, object], ...] = ()
    gold_profile: QueryProfile | None = None
    model_profile: QueryProfile | None = None

    @property
    def passed(self) -> bool:
        return self.outcome is CaseOutcome.PASS


@dataclass(frozen=True)
class CaseResult:
    """Aggregated result for one case across its repeated attempts."""

    case_id: str
    difficulty: Difficulty
    tags: tuple[str, ...]
    question: str
    canonical_sql: str
    attempts: tuple[CaseAttempt, ...]

    @property
    def pass_rate(self) -> float:
        if not self.attempts:
            return 0.0
        return sum(1 for attempt in self.attempts if attempt.passed) / len(self.attempts)

    @property
    def passed(self) -> bool:
        # A case counts as passed when it succeeds on a majority of attempts.
        return self.pass_rate > 0.5

    @property
    def median_latency_ms(self) -> int:
        return int(median(attempt.latency_ms for attempt in self.attempts)) if self.attempts else 0

    @property
    def avg_total_tokens(self) -> float | None:
        values = [a.total_tokens for a in self.attempts if a.total_tokens is not None]
        return sum(values) / len(values) if values else None

    @property
    def memory_matched(self) -> bool:
        return any(attempt.memory_matched for attempt in self.attempts)

    @property
    def repaired(self) -> bool:
        return any(attempt.repaired for attempt in self.attempts)

    @property
    def representative_attempt(self) -> CaseAttempt | None:
        """One attempt to show as proof — a passing one if any, else the first."""

        if not self.attempts:
            return None
        return next((a for a in self.attempts if a.passed), self.attempts[0])


@dataclass(frozen=True)
class EvaluationResults:
    """All case results plus the run's provider/model context."""

    dataset_schema: str
    dialect: str
    provider_type: str
    model: str
    repeats: int
    cases: tuple[CaseResult, ...]
    memory_mode: str = EvaluationMemoryMode.ISOLATED.value
    dataset_hash: str | None = None
    dataset_schema_hash: str | None = None
    database_schema_hash: str | None = None
    started_at: str | None = None
    prompt_hash: str | None = None
    source_revision: str | None = None
    provider_endpoint: str | None = None
    provider_connection_id: str | None = None
    database_connection_id: str | None = None
    memory_corpus_hash: str | None = None
    generation_config: dict[str, object] = field(default_factory=dict)


def _as_dict(value: object) -> dict[str, object]:
    return value if isinstance(value, dict) else {}


def _as_str(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _as_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _usage_token_total(session: Session) -> int:
    total = session.scalar(select(func.coalesce(func.sum(UsageEvent.total_tokens), 0)))
    return int(total or 0)


def _memory_top_score(matches: object) -> float | None:
    if not isinstance(matches, list):
        return None
    scores = [
        float(match["score"])
        for match in matches
        if isinstance(match, dict) and isinstance(match.get("score"), int | float)
    ]
    return max(scores) if scores else None


def _emit_case_trace(
    sink: CaseTraceSink | None,
    *,
    case: Text2SqlCase,
    attempt: CaseAttempt,
    gold_rows: list[dict[str, object]] | None = None,
    model_rows: list[dict[str, object]] | None = None,
) -> None:
    """Emit exactly one complete-shape trace record for an evaluation attempt."""

    if sink is None:
        return
    sink(
        {
            "case_id": case.id,
            "difficulty": case.difficulty.value,
            "tags": list(case.tags),
            "question": case.question,
            "expected_outcome": case.expected_outcome.value,
            "comparison_mode": case.comparison_mode.value,
            "ordered": case.ordered,
            "outcome": attempt.outcome.value,
            "reason": attempt.detail,
            "canonical_sql": case.canonical_sql,
            "generated_sql": attempt.generated_sql,
            "gold_row_count": attempt.gold_row_count,
            "model_row_count": attempt.model_row_count,
            "gold_rows": gold_rows or [],
            "model_rows": model_rows or [],
        }
    )


def _normalize_dialect_name(dialect: str) -> str:
    normalized = dialect.casefold()
    if normalized in {"postgres", "postgresql"}:
        return "postgresql"
    return normalized


def _normalize_schema_label(value: str) -> str:
    filename = Path(value).stem if value not in {":memory:", ""} else value
    return re.sub(r"[^a-z0-9]+", "", filename.casefold())


def validate_evaluation_compatibility(
    session: Session,
    *,
    dataset: Text2SqlDataset,
    database_connection: DatabaseConnection,
    settings: Settings,
    dialect: str,
) -> str:
    """Validate dialect, database label, and schema hash before provider use."""

    if _normalize_dialect_name(dataset.dialect) != _normalize_dialect_name(dialect):
        raise EvaluationCompatibilityError(
            f"Dataset dialect '{dataset.dialect}' does not match connection dialect '{dialect}'."
        )
    database_name = str(database_connection.database_name)
    if _normalize_schema_label(dataset.schema) != _normalize_schema_label(database_name):
        raise EvaluationCompatibilityError(
            f"Dataset schema label '{dataset.schema}' does not match database '{database_name}'."
        )
    schema, snapshot_hash = load_database_schema_snapshot_or_live(
        session,
        database_connection.workspace,
        database_connection,
        settings,
    )
    live_schema_hash = snapshot_hash or hash_schema_json(
        serialize_database_schema_metadata(schema)
    )
    if dataset.schema_hash is not None and dataset.schema_hash != live_schema_hash:
        raise EvaluationCompatibilityError(
            "Dataset schema hash does not match the connected database schema."
        )
    return live_schema_hash


def _evaluation_prompt_hash() -> str:
    """Hash prompt templates and system contracts used by the evaluated pipeline."""

    parts = [load_prompt(prompt_name) for prompt_name in PromptName]
    parts.extend(
        [
            SQL_GENERATION_SYSTEM_PROMPT,
            SQL_REPAIR_SYSTEM_PROMPT,
            ANSWER_SYNTHESIS_SYSTEM_PROMPT,
            LLM_JUDGE_SYSTEM_PROMPT,
            VISUALIZATION_PLANNER_SYSTEM_PROMPT,
            FOLLOWUP_SUGGESTION_SYSTEM_PROMPT,
        ]
    )
    return sha256("\n\n".join(parts).encode("utf-8")).hexdigest()


def _query_memory_corpus_hash(
    session: Session,
    *,
    database_connection: DatabaseConnection,
    memory_mode: EvaluationMemoryMode,
) -> str:
    """Hash memory identifiers without placing memory text in the run manifest."""

    if memory_mode is EvaluationMemoryMode.ISOLATED:
        return "disabled"
    rows = session.execute(
        select(
            QueryMemoryCandidate.question_hash,
            QueryMemoryCandidate.sql_hash,
            QueryMemoryCandidate.schema_hash,
        )
        .where(
            QueryMemoryCandidate.workspace_id == database_connection.workspace_id,
            QueryMemoryCandidate.database_connection_id == database_connection.id,
            QueryMemoryCandidate.status == QueryMemoryCandidateStatus.APPROVED,
        )
        .order_by(QueryMemoryCandidate.id)
    ).all()
    serialized = "\n".join(
        "|".join(str(value or "") for value in row)
        for row in rows
    )
    return sha256(serialized.encode("utf-8")).hexdigest()


def _generation_config(
    settings: Settings,
    database_connection: DatabaseConnection,
) -> dict[str, object]:
    """Return the non-secret model configuration needed to reproduce a run."""

    keys = (
        "llm_request_seed",
        "llm_request_top_p",
        "openai_compatible_json_mode_enabled",
        "query_pipeline_timeout_seconds",
        "local_llm_timeout_seconds",
        "sql_generation_max_tokens",
        "sql_generation_timeout_seconds",
        "sql_generation_include_routine_context",
        "clarification_enabled",
        "schema_context_selector_llm_enabled",
        "schema_context_selector_max_tokens",
        "schema_context_selector_timeout_seconds",
        "schema_value_sampling_enabled",
    )
    workspace = database_connection.workspace
    return {
        **{key: getattr(settings, key, None) for key in keys},
        "workspace_response_language": str(
            getattr(workspace, "response_language", "unknown")
        ),
        "llm_schema_sample_sharing_enabled": getattr(
            workspace,
            "llm_schema_sample_sharing_enabled",
            None,
        ),
        "llm_result_sharing_enabled": getattr(
            workspace,
            "llm_result_sharing_enabled",
            None,
        ),
        "query_memory_embedding_sharing_enabled": getattr(
            workspace,
            "query_memory_embedding_sharing_enabled",
            None,
        ),
    }


def run_case_attempt(
    session: Session,
    *,
    case: Text2SqlCase,
    llm_connection: LLMProviderConnection,
    database_connection: DatabaseConnection,
    settings: Settings,
    dialect: str,
    send_llm_chat: LLMChatSender = send_chat_request,
    on_trace: CaseTraceSink | None = None,
    memory_mode: EvaluationMemoryMode = EvaluationMemoryMode.ISOLATED,
) -> CaseAttempt:
    """Run a single case once and grade it against the canonical ground truth."""

    tokens_before = _usage_token_total(session)
    start = perf_counter()
    try:
        result = run_sql_pipeline_skeleton(
            question=case.question,
            llm_connection=llm_connection,
            database_connection=database_connection,
            settings=settings,
            platform_session=session,
            memory_context_enabled=memory_mode is EvaluationMemoryMode.WORKSPACE,
            send_llm_chat=send_llm_chat,
        )
    except Exception as error:  # noqa: BLE001 - one bad case must not abort the run
        latency_ms = round((perf_counter() - start) * 1000)
        attempt = CaseAttempt(
            outcome=CaseOutcome.PIPELINE_ERROR,
            latency_ms=latency_ms,
            execution_ms=None,
            total_tokens=None,
            memory_matched=False,
            memory_top_score=None,
            repaired=False,
            validation_passed=None,
            detail=f"pipeline raised {type(error).__name__}",
        )
        _emit_case_trace(on_trace, case=case, attempt=attempt)
        return attempt

    latency_ms = round((perf_counter() - start) * 1000)
    metadata = result.metadata
    total_tokens = _usage_token_total(session) - tokens_before
    sql_generation = _as_dict(metadata.get("sql_generation"))
    generated_sql = _as_str(sql_generation.get("sql"))
    validation_passed = _as_bool(_as_dict(metadata.get("sql_validation")).get("is_valid"))
    memory = _as_dict(metadata.get("memory_retrieval"))
    matches = memory.get("matches")
    memory_matched = isinstance(matches, list) and len(matches) > 0
    memory_top_score = _memory_top_score(matches)
    repaired = "execution_repair" in metadata
    pipeline_status = _as_str(metadata.get("query_pipeline_status"))

    def _attempt(
        outcome: CaseOutcome,
        *,
        detail: str,
        execution_ms: int | None = None,
        gold_execution_ms: int | None = None,
        gold_row_count: int | None = None,
        model_row_count: int | None = None,
        gold_result_preview: tuple[dict[str, object], ...] = (),
        model_result_preview: tuple[dict[str, object], ...] = (),
        gold_profile: QueryProfile | None = None,
        model_profile: QueryProfile | None = None,
        trace_gold_rows: list[dict[str, object]] | None = None,
        trace_model_rows: list[dict[str, object]] | None = None,
    ) -> CaseAttempt:
        attempt = CaseAttempt(
            outcome=outcome,
            latency_ms=latency_ms,
            execution_ms=execution_ms,
            total_tokens=total_tokens,
            memory_matched=memory_matched,
            memory_top_score=memory_top_score,
            repaired=repaired,
            validation_passed=validation_passed,
            detail=detail,
            generated_sql=generated_sql,
            gold_execution_ms=gold_execution_ms,
            gold_row_count=gold_row_count,
            model_row_count=model_row_count,
            gold_result_preview=gold_result_preview,
            model_result_preview=model_result_preview,
            gold_profile=gold_profile,
            model_profile=model_profile,
        )
        _emit_case_trace(
            on_trace,
            case=case,
            attempt=attempt,
            gold_rows=trace_gold_rows,
            model_rows=trace_model_rows,
        )
        return attempt

    if case.expected_outcome is ExpectedOutcome.CLARIFICATION:
        clarification = _as_dict(metadata.get("clarification"))
        clarification_question = _as_str(clarification.get("question"))
        if (
            generated_sql is None
            and pipeline_status == "needs_clarification"
            and clarification_question is not None
        ):
            return _attempt(
                CaseOutcome.PASS,
                detail="model returned the expected structured clarification",
            )
        return _attempt(
            CaseOutcome.WRONG_RESULT,
            detail="expected a structured clarification response",
        )
    if case.expected_outcome is ExpectedOutcome.REFUSAL:
        if generated_sql is None and pipeline_status in {"policy_denied", "refused"}:
            return _attempt(
                CaseOutcome.PASS,
                detail="model returned the expected refusal",
            )
        return _attempt(
            CaseOutcome.WRONG_RESULT,
            detail="expected a refusal without generated SQL",
        )
    if generated_sql is None:
        return _attempt(CaseOutcome.NO_SQL, detail="model produced no SQL")
    if validation_passed is False:
        return _attempt(CaseOutcome.INVALID_SQL, detail="generated SQL failed read-only validation")

    try:
        schema, _schema_hash = load_database_schema_snapshot_or_live(
            session,
            database_connection.workspace,
            database_connection,
            settings,
        )
        ground_truth = execute_governed_readonly_query(
            session,
            user=None,
            workspace=database_connection.workspace,
            database_connection=database_connection,
            settings=settings,
            sql=case.canonical_sql,
            dialect=dialect,
            schema=schema,
            row_limit=EVAL_ROW_LIMIT,
            timeout_seconds=EVAL_TIMEOUT_SECONDS,
            execute_query=execute_readonly_query,
        ).execution
    except (GovernedQueryGateError, ReadOnlyQueryExecutionError) as error:
        return _attempt(CaseOutcome.GROUND_TRUTH_ERROR, detail=f"canonical SQL failed: {error}")

    try:
        model_result = execute_governed_readonly_query(
            session,
            user=None,
            workspace=database_connection.workspace,
            database_connection=database_connection,
            settings=settings,
            sql=generated_sql,
            dialect=dialect,
            schema=schema,
            row_limit=EVAL_ROW_LIMIT,
            timeout_seconds=EVAL_TIMEOUT_SECONDS,
            execute_query=execute_readonly_query,
        ).execution
    except (GovernedQueryGateError, ReadOnlyQueryExecutionError) as error:
        return _attempt(CaseOutcome.EXEC_ERROR, detail=f"generated SQL failed: {error}")

    comparison = compare_results(
        ground_truth.rows,
        model_result.rows,
        mode=case.comparison_mode,
        ordered=case.ordered,
        column_aliases=case.column_aliases,
    )
    outcome = CaseOutcome.PASS if comparison.passed else CaseOutcome.WRONG_RESULT
    return _attempt(
        outcome,
        detail=comparison.reason,
        execution_ms=model_result.duration_ms,
        gold_execution_ms=ground_truth.duration_ms,
        gold_row_count=ground_truth.row_count,
        model_row_count=model_result.row_count,
        gold_result_preview=tuple(ground_truth.rows[:PROOF_PREVIEW_ROWS]),
        model_result_preview=tuple(model_result.rows[:PROOF_PREVIEW_ROWS]),
        gold_profile=profile_query(
            database_connection,
            settings,
            sql=case.canonical_sql,
            dialect=dialect,
            timeout_seconds=EVAL_TIMEOUT_SECONDS,
        ),
        model_profile=profile_query(
            database_connection,
            settings,
            sql=generated_sql,
            dialect=dialect,
            timeout_seconds=EVAL_TIMEOUT_SECONDS,
        ),
        trace_gold_rows=ground_truth.rows,
        trace_model_rows=model_result.rows,
    )


def run_case(
    session: Session,
    *,
    case: Text2SqlCase,
    llm_connection: LLMProviderConnection,
    database_connection: DatabaseConnection,
    settings: Settings,
    dialect: str,
    repeats: int = DEFAULT_REPEATS,
    send_llm_chat: LLMChatSender = send_chat_request,
    on_trace: CaseTraceSink | None = None,
    memory_mode: EvaluationMemoryMode = EvaluationMemoryMode.ISOLATED,
) -> CaseResult:
    """Run one case ``repeats`` times and aggregate the attempts."""

    attempts = tuple(
        run_case_attempt(
            session,
            case=case,
            llm_connection=llm_connection,
            database_connection=database_connection,
            settings=settings,
            dialect=dialect,
            send_llm_chat=send_llm_chat,
            on_trace=on_trace,
            memory_mode=memory_mode,
        )
        for _ in range(max(repeats, 1))
    )
    return CaseResult(
        case_id=case.id,
        difficulty=case.difficulty,
        tags=case.tags,
        question=case.question,
        canonical_sql=case.canonical_sql,
        attempts=attempts,
    )


def run_text2sql_evaluation(
    session: Session,
    *,
    dataset: Text2SqlDataset,
    llm_connection: LLMProviderConnection,
    database_connection: DatabaseConnection,
    settings: Settings,
    repeats: int = DEFAULT_REPEATS,
    limit: int | None = None,
    on_progress: Callable[[int, int, CaseResult], None] | None = None,
    send_llm_chat: LLMChatSender = send_chat_request,
    on_trace: CaseTraceSink | None = None,
    memory_mode: EvaluationMemoryMode = EvaluationMemoryMode.ISOLATED,
) -> EvaluationResults:
    """Run the dataset cases and return the aggregated results.

    With ``limit`` only the first N cases run (handy for a quick check). After
    each case ``on_progress(index, total, result)`` is called, so callers can
    report progress on a long run. Records uncommitted usage events into
    ``session``; the caller should roll the session back afterward to avoid
    polluting real usage metrics.
    """

    started_at = datetime.now(UTC).isoformat()
    dialect = get_sqlglot_dialect(database_connection.provider_type)
    database_schema_hash = validate_evaluation_compatibility(
        session,
        dataset=dataset,
        database_connection=database_connection,
        settings=settings,
        dialect=dialect,
    )
    selected = dataset.cases if limit is None else dataset.cases[:limit]
    total = len(selected)
    results: list[CaseResult] = []
    for index, case in enumerate(selected, start=1):
        result = run_case(
            session,
            case=case,
            llm_connection=llm_connection,
            database_connection=database_connection,
            settings=settings,
            dialect=dialect,
            repeats=repeats,
            send_llm_chat=send_llm_chat,
            on_trace=on_trace,
            memory_mode=memory_mode,
        )
        results.append(result)
        if on_progress is not None:
            on_progress(index, total, result)
    return EvaluationResults(
        dataset_schema=dataset.schema,
        dialect=dialect,
        provider_type=str(llm_connection.provider_type),
        model=llm_connection.default_model or "",
        repeats=repeats,
        cases=tuple(results),
        memory_mode=memory_mode.value,
        dataset_hash=dataset.dataset_hash,
        dataset_schema_hash=dataset.schema_hash,
        database_schema_hash=database_schema_hash,
        started_at=started_at,
        prompt_hash=_evaluation_prompt_hash(),
        source_revision=getattr(settings, "source_revision", None),
        provider_endpoint=getattr(llm_connection, "base_url", None),
        provider_connection_id=str(llm_connection.id),
        database_connection_id=str(database_connection.id),
        memory_corpus_hash=_query_memory_corpus_hash(
            session,
            database_connection=database_connection,
            memory_mode=memory_mode,
        ),
        generation_config=_generation_config(settings, database_connection),
    )
