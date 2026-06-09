from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from sql_assistant.platform.models import EvaluationRun, Workspace


def create_evaluation_run(
    session: Session,
    *,
    workspace: Workspace,
    name: str,
    benchmark_type: str,
    dataset_name: str,
    status: str,
    summary: dict[str, object],
    report: dict[str, object],
    provider_type: str | None = None,
    model: str | None = None,
    idempotency_key: str | None = None,
) -> EvaluationRun:
    """Create or update a secretless evaluation run report in the current transaction."""

    normalized_idempotency_key = _normalize_idempotency_key(idempotency_key)
    evaluation_run = None
    if normalized_idempotency_key is not None:
        evaluation_run = session.scalars(
            select(EvaluationRun).where(
                EvaluationRun.workspace_id == workspace.id,
                EvaluationRun.idempotency_key == normalized_idempotency_key,
            )
        ).one_or_none()

    if evaluation_run is None:
        evaluation_run = EvaluationRun(
            workspace=workspace,
            idempotency_key=normalized_idempotency_key,
        )
    evaluation_run.name = name
    evaluation_run.benchmark_type = benchmark_type
    evaluation_run.dataset_name = dataset_name
    evaluation_run.provider_type = provider_type
    evaluation_run.model = model
    evaluation_run.status = status
    evaluation_run.summary_json = summary
    evaluation_run.report_json = report
    session.add(evaluation_run)
    return evaluation_run


def list_evaluation_runs_for_workspace(
    session: Session,
    workspace: Workspace,
) -> list[EvaluationRun]:
    """Return evaluation runs for a workspace from newest to oldest."""

    statement = (
        select(EvaluationRun)
        .where(EvaluationRun.workspace_id == workspace.id)
        .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
    )
    return list(session.scalars(statement).all())


def _normalize_idempotency_key(idempotency_key: str | None) -> str | None:
    if idempotency_key is None:
        return None
    normalized_key = idempotency_key.strip()
    return normalized_key or None
