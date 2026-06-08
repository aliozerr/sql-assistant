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
) -> EvaluationRun:
    """Create a secretless evaluation run report in the current transaction."""

    evaluation_run = EvaluationRun(
        workspace=workspace,
        name=name,
        benchmark_type=benchmark_type,
        dataset_name=dataset_name,
        provider_type=provider_type,
        model=model,
        status=status,
        summary_json=summary,
        report_json=report,
    )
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
