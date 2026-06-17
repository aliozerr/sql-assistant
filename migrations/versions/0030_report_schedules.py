"""add report schedules

Revision ID: 0030_report_schedules
Revises: 0029_saved_reports
Create Date: 2026-06-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030_report_schedules"
down_revision: str | None = "0029_saved_reports"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the report_schedules table."""

    op.create_table(
        "report_schedules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("saved_report_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column(
            "frequency",
            sa.Enum("daily", "weekly", "monthly", name="schedule_frequency"),
            nullable=False,
        ),
        sa.Column("hour_utc", sa.Integer(), nullable=False),
        sa.Column("day_of_week", sa.Integer(), nullable=True),
        sa.Column("day_of_month", sa.Integer(), nullable=True),
        sa.Column("recipients_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_status",
            sa.Enum("success", "error", name="schedule_run_status"),
            nullable=True,
        ),
        sa.Column("last_error", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_report_schedules_workspace_id_workspaces",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["saved_report_id"],
            ["saved_reports.id"],
            name="fk_report_schedules_saved_report_id_saved_reports",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_report_schedules_created_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_report_schedules"),
    )
    op.create_index(
        "ix_report_schedules_workspace_id", "report_schedules", ["workspace_id"]
    )
    op.create_index(
        "ix_report_schedules_saved_report_id", "report_schedules", ["saved_report_id"]
    )
    op.create_index(
        "ix_report_schedules_next_run_at", "report_schedules", ["next_run_at"]
    )


def downgrade() -> None:
    """Drop the report_schedules table."""

    op.drop_index("ix_report_schedules_next_run_at", table_name="report_schedules")
    op.drop_index("ix_report_schedules_saved_report_id", table_name="report_schedules")
    op.drop_index("ix_report_schedules_workspace_id", table_name="report_schedules")
    op.drop_table("report_schedules")
    sa.Enum(name="schedule_run_status").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="schedule_frequency").drop(op.get_bind(), checkfirst=True)
