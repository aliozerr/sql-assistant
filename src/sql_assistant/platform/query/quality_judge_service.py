from __future__ import annotations

from dataclasses import dataclass, field

from sql_assistant.platform.memory.query_memory_retrieval_service import (
    QueryMemoryRetrievalResult,
)
from sql_assistant.platform.query.query_safety_service import QuerySafetyCheckResult


@dataclass(frozen=True)
class DeterministicQualityJudgeResult:
    """Secretless quality signal derived from pipeline metadata only."""

    status: str
    mode: str
    question_sql_alignment: str
    result_answer_alignment: str
    memory_usage_alignment: str
    score: float | None
    warnings: list[str] = field(default_factory=list)
    error_code: str | None = None


def evaluate_deterministic_quality(
    *,
    question: str,
    sql: str | None,
    validation_passed: bool,
    query_safety: QuerySafetyCheckResult | None,
    execution_status: str,
    execution_metadata: dict[str, object] | None = None,
    answer_synthesis_status: str | None = None,
    memory_retrieval: QueryMemoryRetrievalResult | None = None,
) -> DeterministicQualityJudgeResult:
    """Evaluate non-blocking answer quality using deterministic pipeline signals."""

    warnings: list[str] = []
    question_sql_alignment = _question_sql_alignment(
        question=question,
        sql=sql,
        validation_passed=validation_passed,
        query_safety=query_safety,
        warnings=warnings,
    )
    result_answer_alignment = _result_answer_alignment(
        execution_status=execution_status,
        execution_metadata=execution_metadata,
        answer_synthesis_status=answer_synthesis_status,
        warnings=warnings,
    )
    memory_usage_alignment = _memory_usage_alignment(memory_retrieval, warnings)
    status = _overall_status(
        question_sql_alignment,
        result_answer_alignment,
        memory_usage_alignment,
    )
    return DeterministicQualityJudgeResult(
        status=status,
        mode="deterministic",
        question_sql_alignment=question_sql_alignment,
        result_answer_alignment=result_answer_alignment,
        memory_usage_alignment=memory_usage_alignment,
        score=_quality_score(
            question_sql_alignment,
            result_answer_alignment,
            memory_usage_alignment,
        ),
        warnings=warnings,
        error_code=_error_code(status, execution_status, answer_synthesis_status),
    )


def serialize_quality_judge_metadata(
    result: DeterministicQualityJudgeResult,
) -> dict[str, object]:
    """Serialize deterministic quality metadata for assistant message storage."""

    return {
        "status": result.status,
        "mode": result.mode,
        "question_sql_alignment": result.question_sql_alignment,
        "result_answer_alignment": result.result_answer_alignment,
        "memory_usage_alignment": result.memory_usage_alignment,
        "score": result.score,
        "warnings": result.warnings,
        "error_code": result.error_code,
    }


def _question_sql_alignment(
    *,
    question: str,
    sql: str | None,
    validation_passed: bool,
    query_safety: QuerySafetyCheckResult | None,
    warnings: list[str],
) -> str:
    if not question.strip():
        warnings.append("Question was empty.")
        return "failed"
    if not sql:
        warnings.append("No SQL was generated.")
        return "not_run"
    if not validation_passed:
        warnings.append("Generated SQL failed read-only validation.")
        return "failed"
    if query_safety is None:
        warnings.append("Query safety metadata was not available.")
        return "warning"
    if query_safety.status == "passed":
        return "passed"
    warnings.extend(query_safety.warnings)
    return "warning" if query_safety.status == "warning" else "failed"


def _result_answer_alignment(
    *,
    execution_status: str,
    execution_metadata: dict[str, object] | None,
    answer_synthesis_status: str | None,
    warnings: list[str],
) -> str:
    if execution_status == "not_started":
        warnings.append("SQL execution did not start.")
        return "not_run"
    if execution_status == "failed":
        warnings.append("SQL execution failed.")
        return "failed"
    if execution_status != "succeeded":
        warnings.append(f"Unexpected SQL execution status: {execution_status}.")
        return "warning"

    row_count = _integer_metadata(execution_metadata, "row_count")
    columns = _string_list_metadata(execution_metadata, "columns")
    if not columns:
        warnings.append("SQL execution returned no columns.")
        return "warning"
    if row_count == 0:
        warnings.append("SQL execution returned no rows.")
        return "warning"
    if answer_synthesis_status == "failed":
        warnings.append("Answer synthesis failed after SQL execution.")
        return "failed"
    if answer_synthesis_status == "succeeded":
        return "passed"
    warnings.append("Answer synthesis status was not recorded.")
    return "warning"


def _memory_usage_alignment(
    memory_retrieval: QueryMemoryRetrievalResult | None,
    warnings: list[str],
) -> str:
    if memory_retrieval is None or not memory_retrieval.matches:
        return "not_run"
    if memory_retrieval.status != "used":
        return "not_run"
    if any(match.schema_hash_matches is False for match in memory_retrieval.matches):
        warnings.append("Some retrieved memories were excluded because schema hashes differed.")
        return "warning"
    return "passed"


def _overall_status(*signals: str) -> str:
    if "failed" in signals:
        return "failed"
    if "warning" in signals:
        return "warning"
    if any(signal == "passed" for signal in signals):
        return "passed"
    return "not_run"


def _quality_score(*signals: str) -> float | None:
    signal_scores = [_signal_score(signal) for signal in signals]
    applicable_scores = [score for score in signal_scores if score is not None]
    if not applicable_scores:
        return None
    return round(sum(applicable_scores) / len(applicable_scores), 2)


def _signal_score(signal: str) -> float | None:
    if signal == "passed":
        return 1.0
    if signal == "warning":
        return 0.6
    if signal == "failed":
        return 0.0
    return None


def _error_code(
    status: str,
    execution_status: str,
    answer_synthesis_status: str | None,
) -> str | None:
    if status != "failed":
        return None
    if execution_status == "failed":
        return "execution_failed"
    if answer_synthesis_status == "failed":
        return "answer_synthesis_failed"
    return "quality_check_failed"


def _integer_metadata(metadata: dict[str, object] | None, key: str) -> int | None:
    if metadata is None:
        return None
    value = metadata.get(key)
    return value if isinstance(value, int) else None


def _string_list_metadata(metadata: dict[str, object] | None, key: str) -> list[str]:
    if metadata is None:
        return []
    value = metadata.get(key)
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
