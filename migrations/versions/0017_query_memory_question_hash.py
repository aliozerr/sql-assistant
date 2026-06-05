"""add query memory candidate question hash

Revision ID: 0017_query_memory_question_hash
Revises: 0016_chat_message_feedback
Create Date: 2026-06-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0017_query_memory_question_hash"
down_revision: str | None = "0016_chat_message_feedback"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add a bounded natural key for duplicate query memory candidates."""

    op.add_column(
        "query_memory_candidates",
        sa.Column("question_hash", sa.String(length=64), nullable=True),
    )
    op.create_index(
        op.f("ix_query_memory_candidates_question_hash"),
        "query_memory_candidates",
        ["question_hash"],
        unique=False,
    )
    op.create_unique_constraint(
        "uq_query_memory_candidates_workspace_db_question_sql",
        "query_memory_candidates",
        ["workspace_id", "database_connection_id", "question_hash", "sql_hash"],
    )


def downgrade() -> None:
    """Remove query memory candidate question hash."""

    op.drop_constraint(
        "uq_query_memory_candidates_workspace_db_question_sql",
        "query_memory_candidates",
        type_="unique",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_question_hash"),
        table_name="query_memory_candidates",
    )
    op.drop_column("query_memory_candidates", "question_hash")
