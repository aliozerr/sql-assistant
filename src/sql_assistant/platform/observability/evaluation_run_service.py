from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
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

    def _apply(run: EvaluationRun) -> EvaluationRun:
        run.name = name
        run.benchmark_type = benchmark_type
        run.dataset_name = dataset_name
        run.provider_type = provider_type
        run.model = model
        run.status = status
        run.summary_json = summary
        run.report_json = report
        session.add(run)
        return run

    existing = _find_by_idempotency_key(session, workspace, normalized_idempotency_key)
    if existing is not None:
        return _apply(existing)

    evaluation_run = EvaluationRun(
        workspace_id=workspace.id,
        idempotency_key=normalized_idempotency_key,
    )
    if normalized_idempotency_key is None:
        return _apply(evaluation_run)

    # An idempotency key is set: guard the insert against a concurrent run that
    # may have committed the same key first, so a retry updates the existing row
    # instead of failing the partial-unique constraint.
    try:
        with session.begin_nested():
            _apply(evaluation_run)
            session.flush()
    except IntegrityError:
        existing = _find_by_idempotency_key(session, workspace, normalized_idempotency_key)
        if existing is None:
            raise
        return _apply(existing)
    return evaluation_run


def _find_by_idempotency_key(
    session: Session,
    workspace: Workspace,
    normalized_idempotency_key: str | None,
) -> EvaluationRun | None:
    if normalized_idempotency_key is None:
        return None
    return session.scalars(
        select(EvaluationRun).where(
            EvaluationRun.workspace_id == workspace.id,
            EvaluationRun.idempotency_key == normalized_idempotency_key,
        )
    ).one_or_none()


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
