"""add workspace LLM data-sharing consent

Revision ID: 0039_llm_data_consent
Revises: 0038_product_signals
Create Date: 2026-08-03
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0039_llm_data_consent"
down_revision: str | None = "0038_product_signals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add safe-default consent flags for provider-bound database data."""

    for column_name in (
        "llm_schema_sample_sharing_enabled",
        "llm_result_sharing_enabled",
        "query_memory_embedding_sharing_enabled",
    ):
        op.add_column(
            "workspaces",
            sa.Column(
                column_name,
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )


def downgrade() -> None:
    """Remove workspace LLM data-sharing consent flags."""

    for column_name in (
        "query_memory_embedding_sharing_enabled",
        "llm_result_sharing_enabled",
        "llm_schema_sample_sharing_enabled",
    ):
        op.drop_column("workspaces", column_name)
