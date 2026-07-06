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

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from statistics import median
from time import perf_counter

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from sql_assistant.core.config import Settings
from sql_assistant.evaluation.dataset import Difficulty, Text2SqlCase, Text2SqlDataset
from sql_assistant.evaluation.query_profile import QueryProfile, profile_query
from sql_assistant.evaluation.result_comparison import compare_results
from sql_assistant.llm.client import send_chat_request
from sql_assistant.platform.models import (
    DatabaseConnection,
    LLMProviderConnection,
    UsageEvent,
)
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    execute_readonly_query,
)
from sql_assistant.platform.query.query_llm_support import LLMChatSender
from sql_assistant.platform.query.query_pipeline_service import run_sql_pipeline_skeleton
from sql_assistant.platform.query.query_sql_analysis import get_sqlglot_dialect

EVAL_ROW_LIMIT = 5000
EVAL_TIMEOUT_SECONDS = 30
DEFAULT_REPEATS = 3
# Rows of each result kept for the proof report (gold vs. model side by side).
PROOF_PREVIEW_ROWS = 5

# An optional sink for the full per-case trace (gold + model SQL and their *full*
# result rows), streamed out so callers can persist it without bloating memory.
CaseTraceSink = Callable[["dict[str, object]"], None]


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
        return self.pass_rate >= 0.5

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
            send_llm_chat=send_llm_chat,
        )
    except Exception as error:  # noqa: BLE001 - one bad case must not abort the run
        latency_ms = round((perf_counter() - start) * 1000)
        return CaseAttempt(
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
    ) -> CaseAttempt:
        return CaseAttempt(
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

    if generated_sql is None:
        return _attempt(CaseOutcome.NO_SQL, detail="model produced no SQL")
    if validation_passed is False:
        return _attempt(CaseOutcome.INVALID_SQL, detail="generated SQL failed read-only validation")

    try:
        ground_truth = execute_readonly_query(
            database_connection,
            settings,
            case.canonical_sql,
            dialect=dialect,
            row_limit=EVAL_ROW_LIMIT,
            timeout_seconds=EVAL_TIMEOUT_SECONDS,
        )
    except ReadOnlyQueryExecutionError as error:
        return _attempt(CaseOutcome.GROUND_TRUTH_ERROR, detail=f"canonical SQL failed: {error}")

    try:
        model_result = execute_readonly_query(
            database_connection,
            settings,
            generated_sql,
            dialect=dialect,
            row_limit=EVAL_ROW_LIMIT,
            timeout_seconds=EVAL_TIMEOUT_SECONDS,
        )
    except ReadOnlyQueryExecutionError as error:
        return _attempt(CaseOutcome.EXEC_ERROR, detail=f"generated SQL failed: {error}")

    comparison = compare_results(
        ground_truth.rows,
        model_result.rows,
        mode=case.comparison_mode,
        ordered=case.ordered,
    )
    outcome = CaseOutcome.PASS if comparison.passed else CaseOutcome.WRONG_RESULT
    if on_trace is not None:
        # Stream the full gold + model result rows so callers can persist them and
        # later audit whether a wrong_result was truly wrong or a grading artifact.
        on_trace(
            {
                "case_id": case.id,
                "difficulty": case.difficulty.value,
                "tags": list(case.tags),
                "question": case.question,
                "comparison_mode": case.comparison_mode.value,
                "ordered": case.ordered,
                "outcome": outcome.value,
                "reason": comparison.reason,
                "canonical_sql": case.canonical_sql,
                "generated_sql": generated_sql,
                "gold_row_count": ground_truth.row_count,
                "model_row_count": model_result.row_count,
                "gold_rows": ground_truth.rows,
                "model_rows": model_result.rows,
            }
        )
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
) -> EvaluationResults:
    """Run the dataset cases and return the aggregated results.

    With ``limit`` only the first N cases run (handy for a quick check). After
    each case ``on_progress(index, total, result)`` is called, so callers can
    report progress on a long run. Records uncommitted usage events into
    ``session``; the caller should roll the session back afterward to avoid
    polluting real usage metrics.
    """

    dialect = get_sqlglot_dialect(database_connection.provider_type)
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
    )
