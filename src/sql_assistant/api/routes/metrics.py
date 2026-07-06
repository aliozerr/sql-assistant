from __future__ import annotations

from dataclasses import asdict
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from sql_assistant.api.routes.workspace_common import (
    get_workspace_for_member_or_404,
    raise_workspace_forbidden_error,
)
from sql_assistant.auth.dependencies import get_current_user
from sql_assistant.db.session import get_db_session
from sql_assistant.maintenance.usage_metrics import reset_workspace_usage_metrics
from sql_assistant.platform.models import User, Workspace, WorkspaceRole
from sql_assistant.platform.observability.metrics_service import (
    WorkspaceMetricsSummary,
    get_workspace_metrics_summary,
)
from sql_assistant.platform.schemas import (
    MetricsCountResponse,
    MetricsDailyUsageResponse,
    MetricsModelSummaryResponse,
    MetricsOperationSummaryResponse,
    MetricsTotalsResponse,
    WorkspaceMetricsResetResponse,
    WorkspaceMetricsSummaryResponse,
)
from sql_assistant.platform.workspace.session_service import (
    WorkspaceAccessError,
    WorkspaceRoleError,
    require_workspace_role,
)

router = APIRouter(prefix="/workspaces", tags=["metrics"])


def to_workspace_metrics_summary_response(
    workspace: Workspace,
    summary: WorkspaceMetricsSummary,
) -> WorkspaceMetricsSummaryResponse:
    """Convert workspace metrics aggregates into the public response model."""

    return WorkspaceMetricsSummaryResponse(
        workspace_id=workspace.id,
        totals=MetricsTotalsResponse(**asdict(summary.totals)),
        status_counts=[
            MetricsCountResponse(**asdict(count)) for count in summary.status_counts
        ],
        operation_counts=[
            MetricsCountResponse(**asdict(count)) for count in summary.operation_counts
        ],
        operation_summaries=[
            MetricsOperationSummaryResponse(**asdict(operation_summary))
            for operation_summary in summary.operation_summaries
        ],
        model_summaries=[
            MetricsModelSummaryResponse(**asdict(model_summary))
            for model_summary in summary.model_summaries
        ],
        daily_usage=[
            MetricsDailyUsageResponse(**asdict(daily_usage))
            for daily_usage in summary.daily_usage
        ],
    )


@router.get("/{workspace_id}/metrics/summary", response_model=WorkspaceMetricsSummaryResponse)
def get_workspace_metrics_summary_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceMetricsSummaryResponse:
    """Return aggregate metrics for a workspace that the current user can administer."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    summary = get_workspace_metrics_summary(session, workspace)
    return to_workspace_metrics_summary_response(workspace, summary)


@router.post("/{workspace_id}/metrics/reset", response_model=WorkspaceMetricsResetResponse)
def reset_workspace_metrics_endpoint(
    workspace_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_db_session)],
) -> WorkspaceMetricsResetResponse:
    """Clear a workspace's usage metrics, recording the work as a maintenance run."""

    workspace = get_workspace_for_member_or_404(session, workspace_id, current_user)
    try:
        require_workspace_role(session, current_user, workspace, WorkspaceRole.ADMIN)
    except WorkspaceAccessError as error:
        raise_workspace_forbidden_error(error)
    except WorkspaceRoleError as error:
        raise_workspace_forbidden_error(error)

    maintenance_run = reset_workspace_usage_metrics(session, workspace, user=current_user)
    deleted_count = maintenance_run.summary_json.get("deleted_event_count", 0)
    return WorkspaceMetricsResetResponse(
        workspace_id=workspace.id,
        deleted_event_count=deleted_count if isinstance(deleted_count, int) else 0,
    )
