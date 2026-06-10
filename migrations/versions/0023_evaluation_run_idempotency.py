"""add evaluation run idempotency key

Revision ID: 0023_eval_run_idem
Revises: 0022_maintenance_runs
Create Date: 2026-06-09
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0023_eval_run_idem"
down_revision: str | None = "0022_maintenance_runs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add an optional idempotency key for logical evaluation runs."""

    op.add_column(
        "evaluation_runs",
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
    )
    op.create_index(
        "uq_evaluation_runs_workspace_idempotency",
        "evaluation_runs",
        ["workspace_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        sqlite_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    """Remove evaluation run idempotency storage."""

    op.drop_index(
        "uq_evaluation_runs_workspace_idempotency",
        table_name="evaluation_runs",
    )
    op.drop_column("evaluation_runs", "idempotency_key")
