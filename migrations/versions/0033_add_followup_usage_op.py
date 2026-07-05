"""add followup suggestions usage operation

Revision ID: 0033_add_followup_usage_op
Revises: 0032_dashboards
Create Date: 2026-07-04
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0033_add_followup_usage_op"
down_revision: str | None = "0032_dashboards"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the follow-up suggestions option to the persisted usage operation enum."""

    op.execute("ALTER TYPE usage_operation_type ADD VALUE IF NOT EXISTS 'followup_suggestions'")


def downgrade() -> None:
    """Leave the followup_suggestions enum value in place on downgrade.

    Postgres cannot drop a single enum value without rebuilding the type, so
    (matching the precedent in 0007/0028) the value is left in place; it is
    simply never written again once this migration is rolled back.
    """

    pass
