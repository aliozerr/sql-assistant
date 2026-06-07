"""create evaluation runs

Revision ID: 0021_evaluation_runs
Revises: 0020_usage_events
Create Date: 2026-06-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0021_evaluation_runs"
down_revision: str | None = "0020_usage_events"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create workspace-scoped evaluation run storage."""

    op.create_table(
        "evaluation_runs",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("benchmark_type", sa.String(length=80), nullable=False),
        sa.Column("dataset_name", sa.String(length=120), nullable=False),
        sa.Column("provider_type", sa.String(length=80), nullable=True),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("report_json", sa.JSON(), nullable=False),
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
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_evaluation_runs_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_runs")),
    )
    op.create_index(
        op.f("ix_evaluation_runs_benchmark_type"),
        "evaluation_runs",
        ["benchmark_type"],
    )
    op.create_index(
        op.f("ix_evaluation_runs_dataset_name"),
        "evaluation_runs",
        ["dataset_name"],
    )
    op.create_index(op.f("ix_evaluation_runs_model"), "evaluation_runs", ["model"])
    op.create_index(
        op.f("ix_evaluation_runs_provider_type"),
        "evaluation_runs",
        ["provider_type"],
    )
    op.create_index(op.f("ix_evaluation_runs_status"), "evaluation_runs", ["status"])
    op.create_index(
        op.f("ix_evaluation_runs_workspace_id"),
        "evaluation_runs",
        ["workspace_id"],
    )


def downgrade() -> None:
    """Drop workspace-scoped evaluation run storage."""

    op.drop_index(op.f("ix_evaluation_runs_workspace_id"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_status"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_provider_type"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_model"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_dataset_name"), table_name="evaluation_runs")
    op.drop_index(op.f("ix_evaluation_runs_benchmark_type"), table_name="evaluation_runs")
    op.drop_table("evaluation_runs")
