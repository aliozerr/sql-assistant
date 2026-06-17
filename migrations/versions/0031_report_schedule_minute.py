"""add minute to report schedules

Revision ID: 0031_report_schedule_minute
Revises: 0030_report_schedules
Create Date: 2026-06-17
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031_report_schedule_minute"
down_revision: str | None = "0030_report_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add a 15-minute-resolution minute column to report schedules."""

    op.add_column(
        "report_schedules",
        sa.Column("minute_utc", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    """Drop the minute column from report schedules."""

    op.drop_column("report_schedules", "minute_utc")
