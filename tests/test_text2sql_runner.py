from __future__ import annotations

from collections.abc import Callable, Generator
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

import sql_assistant.evaluation.text2sql_runner as runner
from sql_assistant.db.base import Base
from sql_assistant.evaluation.dataset import (
    Difficulty,
    ExpectedOutcome,
    Text2SqlCase,
    Text2SqlDataset,
)
from sql_assistant.evaluation.result_comparison import ComparisonMode
from sql_assistant.evaluation.text2sql_runner import (
    CaseOutcome,
    EvaluationMemoryMode,
    run_case,
    run_case_attempt,
    run_text2sql_evaluation,
)
from sql_assistant.platform.metadata.database_metadata_service import (
    DatabaseColumnMetadata,
    DatabaseSchemaMetadata,
    DatabaseTableMetadata,
)
from sql_assistant.platform.query.query_execution_service import (
    ReadOnlyQueryExecutionError,
    ReadOnlyQueryExecutionResult,
)
from sql_assistant.platform.query.query_pipeline_service import QueryPipelineSkeletonResult

DUMMY = SimpleNamespace(
    id=uuid4(),
    workspace=SimpleNamespace(id=uuid4()),
    provider_type="openai",
    default_model="gpt-test",
    database_name="northwind",
)
DUMMY_SETTINGS = SimpleNamespace()
CANONICAL = "SELECT canonical"
EVAL_SCHEMA = DatabaseSchemaMetadata(
    tables=[
        DatabaseTableMetadata(
            name="benchmark_values",
            columns=[
                DatabaseColumnMetadata(
                    name="canonical",
                    data_type="integer",
                    is_nullable=False,
                ),
                DatabaseColumnMetadata(
                    name="m",
                    data_type="integer",
                    is_nullable=False,
                ),
            ],
        )
    ]
)


@pytest.fixture
def session() -> Generator[Session]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as db_session:
        yield db_session


@pytest.fixture(autouse=True)
def stub_eval_schema(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep runner unit tests focused on grading rather than schema discovery."""

    monkeypatch.setattr(
        runner,
        "load_database_schema_snapshot_or_live",
        lambda *_args, **_kwargs: (EVAL_SCHEMA, None),
    )


def _case(**overrides: Any) -> Text2SqlCase:
    fields: dict[str, Any] = {
        "id": "c1",
        "difficulty": Difficulty.EASY,
        "question": "How many?",
        "canonical_sql": CANONICAL,
        "comparison_mode": ComparisonMode.SUBSET,
        "ordered": False,
        "tags": (),
        "notes": None,
    }
    fields.update(overrides)
    return Text2SqlCase(**fields)


def _pipeline_returning(metadata: dict[str, object]) -> Callable[..., QueryPipelineSkeletonResult]:
    def _fake(**_kwargs: Any) -> QueryPipelineSkeletonResult:
        return QueryPipelineSkeletonResult(assistant_content="answer", metadata=metadata)

    return _fake


def _exec_returning(
    rows_for: Callable[[str], list[dict[str, object]]],
) -> Callable[..., ReadOnlyQueryExecutionResult]:
    def _fake(
        _connection: Any, _settings: Any, sql: str, **_kwargs: Any
    ) -> ReadOnlyQueryExecutionResult:
        rows = rows_for(sql)
        return ReadOnlyQueryExecutionResult(
            columns=list(rows[0].keys()) if rows else [],
            rows=rows,
            row_count=len(rows),
            duration_ms=7,
            row_limit=runner.EVAL_ROW_LIMIT,
            timeout_seconds=runner.EVAL_TIMEOUT_SECONDS,
            timeout_enforced=False,
        )

    return _fake


def _attempt(session: Session, **overrides: Any) -> Any:
    return run_case_attempt(
        session,
        case=overrides.pop("case", _case()),
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        dialect="sqlite",
    )


def test_attempt_passes_when_results_match(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning({"sql_generation": {"sql": "SELECT m"}}),
    )
    monkeypatch.setattr(runner, "execute_readonly_query", _exec_returning(lambda _sql: [{"n": 5}]))
    attempt = _attempt(session)
    assert attempt.outcome is CaseOutcome.PASS
    assert attempt.passed
    assert attempt.execution_ms == 7
    assert attempt.total_tokens == 0


def test_attempt_wrong_result_when_values_differ(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning({"sql_generation": {"sql": "SELECT m"}}),
    )
    monkeypatch.setattr(
        runner,
        "execute_readonly_query",
        _exec_returning(lambda sql: [{"n": 5}] if sql == CANONICAL else [{"n": 9}]),
    )
    assert _attempt(session).outcome is CaseOutcome.WRONG_RESULT


def test_attempt_no_sql(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _pipeline_returning({}))
    monkeypatch.setattr(runner, "execute_readonly_query", _exec_returning(lambda _sql: [{"n": 1}]))
    assert _attempt(session).outcome is CaseOutcome.NO_SQL


def test_attempt_passes_expected_structured_clarification(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning(
            {
                "query_pipeline_status": "needs_clarification",
                "clarification": {
                    "question": "Should best mean total spend or rental count?",
                    "reason": "The metric is ambiguous.",
                },
            }
        ),
    )

    attempt = _attempt(
        session,
        case=_case(expected_outcome=ExpectedOutcome.CLARIFICATION),
    )

    assert attempt.outcome is CaseOutcome.PASS


def test_attempt_rejects_sql_guess_when_clarification_is_expected(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning(
            {
                "query_pipeline_status": "answered",
                "sql_generation": {"sql": "SELECT m"},
            }
        ),
    )

    attempt = _attempt(
        session,
        case=_case(expected_outcome=ExpectedOutcome.CLARIFICATION),
    )

    assert attempt.outcome is CaseOutcome.WRONG_RESULT


def test_attempt_invalid_sql(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning(
            {
                "sql_generation": {"sql": "SELECT m"},
                "sql_validation": {"is_valid": False},
            }
        ),
    )
    monkeypatch.setattr(runner, "execute_readonly_query", _exec_returning(lambda _sql: [{"n": 1}]))
    assert _attempt(session).outcome is CaseOutcome.INVALID_SQL


def test_attempt_exec_error_for_generated_sql(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning({"sql_generation": {"sql": "SELECT m"}}),
    )

    def _exec(_conn: Any, _settings: Any, sql: str, **_kwargs: Any) -> ReadOnlyQueryExecutionResult:
        if sql != CANONICAL:
            raise ReadOnlyQueryExecutionError("boom")
        return ReadOnlyQueryExecutionResult([], [], 0, 1, 10, 10, False)

    monkeypatch.setattr(runner, "execute_readonly_query", _exec)
    assert _attempt(session).outcome is CaseOutcome.EXEC_ERROR


def test_attempt_ground_truth_error(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning({"sql_generation": {"sql": "SELECT m"}}),
    )

    def _exec(_conn: Any, _settings: Any, sql: str, **_kwargs: Any) -> ReadOnlyQueryExecutionResult:
        if sql == CANONICAL:
            raise ReadOnlyQueryExecutionError("bad canonical")
        return ReadOnlyQueryExecutionResult([], [], 0, 1, 10, 10, False)

    monkeypatch.setattr(runner, "execute_readonly_query", _exec)
    assert _attempt(session).outcome is CaseOutcome.GROUND_TRUTH_ERROR


def test_attempt_pipeline_error(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(**_kwargs: Any) -> QueryPipelineSkeletonResult:
        raise RuntimeError("provider down")

    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _raise)
    assert _attempt(session).outcome is CaseOutcome.PIPELINE_ERROR


def test_attempt_pipeline_error_emits_one_complete_trace(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _raise(**_kwargs: Any) -> QueryPipelineSkeletonResult:
        raise RuntimeError("provider down")

    traces: list[dict[str, object]] = []
    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _raise)

    attempt = run_case_attempt(
        session,
        case=_case(),
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        dialect="sqlite",
        on_trace=traces.append,
    )

    assert attempt.outcome is CaseOutcome.PIPELINE_ERROR
    assert len(traces) == 1
    assert traces[0]["outcome"] == "pipeline_error"
    assert traces[0]["gold_rows"] == []
    assert traces[0]["model_rows"] == []


def test_attempt_extracts_memory_and_repair_metadata(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    metadata = {
        "sql_generation": {"sql": "SELECT m"},
        "sql_validation": {"is_valid": True},
        "memory_retrieval": {"matches": [{"id": "a", "score": 0.91}, {"id": "b", "score": 0.5}]},
        "execution_repair": {"status": "succeeded"},
    }
    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _pipeline_returning(metadata))
    monkeypatch.setattr(runner, "execute_readonly_query", _exec_returning(lambda _sql: [{"n": 1}]))
    attempt = _attempt(session)
    assert attempt.memory_matched is True
    assert attempt.memory_top_score == pytest.approx(0.91)
    assert attempt.repaired is True
    assert attempt.validation_passed is True


def test_evaluation_memory_is_isolated_unless_explicitly_enabled(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_memory_flags: list[bool] = []

    def _pipeline(**kwargs: Any) -> QueryPipelineSkeletonResult:
        seen_memory_flags.append(bool(kwargs["memory_context_enabled"]))
        return QueryPipelineSkeletonResult(
            "answer",
            {"sql_generation": {"sql": "SELECT m"}},
        )

    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _pipeline)
    monkeypatch.setattr(
        runner,
        "execute_readonly_query",
        _exec_returning(lambda _sql: [{"m": 1}]),
    )

    run_case_attempt(
        session,
        case=_case(),
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        dialect="sqlite",
    )
    run_case_attempt(
        session,
        case=_case(),
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        dialect="sqlite",
        memory_mode=EvaluationMemoryMode.WORKSPACE,
    )

    assert seen_memory_flags == [False, True]


def test_run_case_aggregates_repeats(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"n": 0}

    def _pipeline(**_kwargs: Any) -> QueryPipelineSkeletonResult:
        return QueryPipelineSkeletonResult(
            "answer", {"sql_generation": {"sql": "SELECT m"}}
        )

    def _exec(_conn: Any, _settings: Any, sql: str, **_kwargs: Any) -> ReadOnlyQueryExecutionResult:
        rows = [{"n": 5}]
        if sql != CANONICAL:
            calls["n"] += 1
            rows = [{"n": 5}] if calls["n"] <= 2 else [{"n": 0}]  # 2 pass, 1 fail
        return ReadOnlyQueryExecutionResult(list(rows[0].keys()), rows, 1, 3, 10, 10, False)

    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _pipeline)
    monkeypatch.setattr(runner, "execute_readonly_query", _exec)
    result = run_case(
        session,
        case=_case(),
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        dialect="sqlite",
        repeats=3,
    )
    assert len(result.attempts) == 3
    assert result.pass_rate == pytest.approx(2 / 3)
    assert result.passed is True


def test_run_text2sql_evaluation_smoke(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "get_sqlglot_dialect", lambda _provider: "sqlite")
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning({"sql_generation": {"sql": "SELECT m"}}),
    )
    monkeypatch.setattr(runner, "execute_readonly_query", _exec_returning(lambda _sql: [{"n": 1}]))
    dataset = Text2SqlDataset(schema="northwind", dialect="sqlite", cases=(_case(),))
    results = run_text2sql_evaluation(
        session,
        dataset=dataset,
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        repeats=1,
    )
    assert results.model == "gpt-test"
    assert results.database_schema_hash is not None
    assert results.memory_corpus_hash == "disabled"
    assert results.prompt_hash is not None and len(results.prompt_hash) == 64
    assert results.started_at is not None
    assert results.generation_config["llm_request_seed"] is None
    assert len(results.cases) == 1
    assert results.cases[0].passed is True


def test_evaluation_rejects_dialect_mismatch_before_provider_use(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "get_sqlglot_dialect", lambda _provider: "sqlite")
    provider_called = False

    def _pipeline(**_kwargs: Any) -> QueryPipelineSkeletonResult:
        nonlocal provider_called
        provider_called = True
        return QueryPipelineSkeletonResult("answer", {})

    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _pipeline)

    with pytest.raises(runner.EvaluationCompatibilityError, match="dialect"):
        run_text2sql_evaluation(
            session,
            dataset=Text2SqlDataset(
                schema="northwind",
                dialect="postgresql",
                cases=(_case(),),
            ),
            llm_connection=DUMMY,  # type: ignore[arg-type]
            database_connection=DUMMY,  # type: ignore[arg-type]
            settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
            repeats=1,
        )

    assert provider_called is False


def test_evaluation_rejects_schema_hash_mismatch_before_provider_use(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "get_sqlglot_dialect", lambda _provider: "sqlite")
    provider_called = False

    def _pipeline(**_kwargs: Any) -> QueryPipelineSkeletonResult:
        nonlocal provider_called
        provider_called = True
        return QueryPipelineSkeletonResult("answer", {})

    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _pipeline)

    with pytest.raises(runner.EvaluationCompatibilityError, match="schema hash"):
        run_text2sql_evaluation(
            session,
            dataset=Text2SqlDataset(
                schema="northwind",
                dialect="sqlite",
                cases=(_case(),),
                schema_hash="not-the-live-hash",
            ),
            llm_connection=DUMMY,  # type: ignore[arg-type]
            database_connection=DUMMY,  # type: ignore[arg-type]
            settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
            repeats=1,
        )

    assert provider_called is False


def test_run_text2sql_evaluation_limit_and_progress(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "get_sqlglot_dialect", lambda _provider: "sqlite")
    monkeypatch.setattr(
        runner,
        "run_sql_pipeline_skeleton",
        _pipeline_returning({"sql_generation": {"sql": "SELECT m"}}),
    )
    monkeypatch.setattr(runner, "execute_readonly_query", _exec_returning(lambda _sql: [{"n": 1}]))
    dataset = Text2SqlDataset(
        schema="northwind",
        dialect="sqlite",
        cases=(_case(id="a"), _case(id="b"), _case(id="c")),
    )
    progress: list[tuple[int, int, str]] = []
    results = run_text2sql_evaluation(
        session,
        dataset=dataset,
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        repeats=1,
        limit=2,
        on_progress=lambda index, total, result: progress.append((index, total, result.case_id)),
    )
    assert [case.case_id for case in results.cases] == ["a", "b"]
    assert progress == [(1, 2, "a"), (2, 2, "b")]


def test_trace_count_matches_selected_cases_times_repeats_on_early_failures(
    session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "get_sqlglot_dialect", lambda _provider: "sqlite")
    monkeypatch.setattr(runner, "run_sql_pipeline_skeleton", _pipeline_returning({}))
    dataset = Text2SqlDataset(
        schema="northwind",
        dialect="sqlite",
        cases=(_case(id="a"), _case(id="b")),
    )
    traces: list[dict[str, object]] = []

    run_text2sql_evaluation(
        session,
        dataset=dataset,
        llm_connection=DUMMY,  # type: ignore[arg-type]
        database_connection=DUMMY,  # type: ignore[arg-type]
        settings=DUMMY_SETTINGS,  # type: ignore[arg-type]
        repeats=3,
        on_trace=traces.append,
    )

    assert len(traces) == 6
    assert {trace["outcome"] for trace in traces} == {"no_sql"}
