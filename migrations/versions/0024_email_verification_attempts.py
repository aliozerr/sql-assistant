"""add email verification attempt counter

Revision ID: 0024_email_verify_attempts
Revises: 0023_eval_run_idem
Create Date: 2026-06-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0024_email_verify_attempts"
down_revision: str | None = "0023_eval_run_idem"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Track failed verification attempts so codes can be burned after a limit."""

    op.add_column(
        "email_verification_codes",
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )


def downgrade() -> None:
    """Remove the email verification attempt counter."""

    op.drop_column("email_verification_codes", "attempt_count")
