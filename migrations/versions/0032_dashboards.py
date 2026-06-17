"""add report dashboards

Revision ID: 0032_dashboards
Revises: 0031_report_schedule_minute
Create Date: 2026-06-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0032_dashboards"
down_revision: str | None = "0031_report_schedule_minute"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the dashboards and dashboard_items tables."""

    op.create_table(
        "dashboards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_dashboards_workspace_id_workspaces",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_dashboards_created_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dashboards"),
        sa.UniqueConstraint(
            "workspace_id", "name", name="uq_dashboards_workspace_id_name"
        ),
    )
    op.create_index("ix_dashboards_workspace_id", "dashboards", ["workspace_id"])

    op.create_table(
        "dashboard_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("dashboard_id", sa.Uuid(), nullable=False),
        sa.Column("saved_report_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["dashboard_id"],
            ["dashboards.id"],
            name="fk_dashboard_items_dashboard_id_dashboards",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["saved_report_id"],
            ["saved_reports.id"],
            name="fk_dashboard_items_saved_report_id_saved_reports",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_dashboard_items"),
        sa.UniqueConstraint(
            "dashboard_id",
            "saved_report_id",
            name="uq_dashboard_items_dashboard_id_saved_report_id",
        ),
    )
    op.create_index(
        "ix_dashboard_items_dashboard_id", "dashboard_items", ["dashboard_id"]
    )
    op.create_index(
        "ix_dashboard_items_saved_report_id", "dashboard_items", ["saved_report_id"]
    )


def downgrade() -> None:
    """Drop the dashboard tables."""

    op.drop_index("ix_dashboard_items_saved_report_id", table_name="dashboard_items")
    op.drop_index("ix_dashboard_items_dashboard_id", table_name="dashboard_items")
    op.drop_table("dashboard_items")
    op.drop_index("ix_dashboards_workspace_id", table_name="dashboards")
    op.drop_table("dashboards")
