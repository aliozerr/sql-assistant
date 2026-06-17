from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from sql_assistant.platform.models import Dashboard, DashboardItem, SavedReport, User, Workspace


class DuplicateDashboardNameError(ValueError):
    """Raised when a dashboard name already exists in the workspace."""


class DashboardValidationError(ValueError):
    """Raised when a dashboard references reports outside its workspace."""


def normalize_dashboard_name(name: str) -> str:
    return name.strip()


def get_dashboard_by_name(session: Session, workspace: Workspace, name: str) -> Dashboard | None:
    statement = select(Dashboard).where(
        Dashboard.workspace_id == workspace.id,
        Dashboard.name == normalize_dashboard_name(name),
    )
    return session.scalars(statement).first()


def list_dashboards(session: Session, workspace: Workspace) -> list[Dashboard]:
    statement = (
        select(Dashboard)
        .where(Dashboard.workspace_id == workspace.id)
        .options(selectinload(Dashboard.items))
        .order_by(Dashboard.created_at.desc())
    )
    return list(session.scalars(statement).all())


def get_dashboard(session: Session, workspace: Workspace, dashboard_id: UUID) -> Dashboard | None:
    statement = (
        select(Dashboard)
        .where(Dashboard.id == dashboard_id, Dashboard.workspace_id == workspace.id)
        .options(selectinload(Dashboard.items))
    )
    return session.scalars(statement).first()


def _ordered_items_for_reports(
    session: Session, workspace: Workspace, saved_report_ids: list[UUID]
) -> list[DashboardItem]:
    """Build ordered dashboard items, rejecting reports outside the workspace.

    Duplicate ids are collapsed to the first occurrence so a report appears at
    most once, matching the unique (dashboard_id, saved_report_id) constraint.
    """

    seen: set[UUID] = set()
    unique_ids: list[UUID] = []
    for report_id in saved_report_ids:
        if report_id not in seen:
            seen.add(report_id)
            unique_ids.append(report_id)
    if not unique_ids:
        return []

    found = set(
        session.scalars(
            select(SavedReport.id).where(
                SavedReport.workspace_id == workspace.id,
                SavedReport.id.in_(unique_ids),
            )
        ).all()
    )
    missing = [rid for rid in unique_ids if rid not in found]
    if missing:
        raise DashboardValidationError(
            "One or more reports do not belong to this workspace."
        )
    return [
        DashboardItem(saved_report_id=report_id, position=position)
        for position, report_id in enumerate(unique_ids)
    ]


def create_dashboard(
    session: Session,
    *,
    workspace: Workspace,
    user: User,
    name: str,
    saved_report_ids: list[UUID],
) -> Dashboard:
    """Create a dashboard with an ordered set of member reports."""

    normalized_name = normalize_dashboard_name(name)
    if get_dashboard_by_name(session, workspace, normalized_name) is not None:
        raise DuplicateDashboardNameError("A dashboard with this name already exists.")

    dashboard = Dashboard(
        workspace_id=workspace.id,
        created_by_user_id=user.id,
        name=normalized_name,
        items=_ordered_items_for_reports(session, workspace, saved_report_ids),
    )
    session.add(dashboard)
    session.flush()
    return dashboard


def update_dashboard(
    session: Session,
    *,
    workspace: Workspace,
    dashboard: Dashboard,
    name: str | None = None,
    saved_report_ids: list[UUID] | None = None,
) -> Dashboard:
    """Rename a dashboard and/or replace its ordered membership."""

    if name is not None:
        normalized_name = normalize_dashboard_name(name)
        existing = get_dashboard_by_name(session, workspace, normalized_name)
        if existing is not None and existing.id != dashboard.id:
            raise DuplicateDashboardNameError("A dashboard with this name already exists.")
        dashboard.name = normalized_name

    if saved_report_ids is not None:
        new_items = _ordered_items_for_reports(session, workspace, saved_report_ids)
        # Drop the old rows and flush the DELETEs before inserting the new ones,
        # otherwise re-adding the same report collides with the still-present row
        # on the unique (dashboard_id, saved_report_id) constraint.
        dashboard.items.clear()
        session.flush()
        dashboard.items.extend(new_items)

    session.flush()
    return dashboard


def delete_dashboard(session: Session, dashboard: Dashboard) -> None:
    session.delete(dashboard)
    session.flush()
