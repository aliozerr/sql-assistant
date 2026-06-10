"""create maintenance runs

Revision ID: 0022_maintenance_runs
Revises: 0021_evaluation_runs
Create Date: 2026-06-08
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0022_maintenance_runs"
down_revision: str | None = "0021_evaluation_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create maintenance run status storage."""

    op.create_table(
        "maintenance_runs",
        sa.Column("workspace_id", sa.Uuid(), nullable=True),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("task_name", sa.String(length=120), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "running",
                "succeeded",
                "failed",
                "skipped",
                name="maintenance_run_status",
            ),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("error_message", sa.String(length=240), nullable=True),
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_maintenance_runs_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_maintenance_runs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_maintenance_runs")),
    )
    op.create_index(op.f("ix_maintenance_runs_status"), "maintenance_runs", ["status"])
    op.create_index(
        op.f("ix_maintenance_runs_task_name"),
        "maintenance_runs",
        ["task_name"],
    )
    op.create_index(op.f("ix_maintenance_runs_user_id"), "maintenance_runs", ["user_id"])
    op.create_index(
        op.f("ix_maintenance_runs_workspace_id"),
        "maintenance_runs",
        ["workspace_id"],
    )


def downgrade() -> None:
    """Drop maintenance run status storage."""

    op.drop_index(op.f("ix_maintenance_runs_workspace_id"), table_name="maintenance_runs")
    op.drop_index(op.f("ix_maintenance_runs_user_id"), table_name="maintenance_runs")
    op.drop_index(op.f("ix_maintenance_runs_task_name"), table_name="maintenance_runs")
    op.drop_index(op.f("ix_maintenance_runs_status"), table_name="maintenance_runs")
    op.drop_table("maintenance_runs")
    sa.Enum(name="maintenance_run_status").drop(op.get_bind(), checkfirst=True)
