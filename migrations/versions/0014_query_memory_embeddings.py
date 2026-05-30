"""create query memory embeddings

Revision ID: 0014_query_memory_embeddings
Revises: 0013_routine_snapshots
Create Date: 2026-05-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0014_query_memory_embeddings"
down_revision: str | None = "0013_routine_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create embedding storage for approved query memory."""

    op.create_table(
        "query_memory_embeddings",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("database_connection_id", sa.Uuid(), nullable=False),
        sa.Column("query_memory_candidate_id", sa.Uuid(), nullable=False),
        sa.Column("embedding_text", sa.String(length=12000), nullable=False),
        sa.Column("embedding_json", sa.JSON(), nullable=False),
        sa.Column("embedding_provider_type", sa.String(length=80), nullable=True),
        sa.Column("embedding_model", sa.String(length=255), nullable=True),
        sa.Column("embedding_dimensions", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "pending",
                "embedded",
                "failed",
                name="query_memory_embedding_status",
            ),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name=op.f("fk_query_memory_embeddings_database_connection_id_database_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["query_memory_candidate_id"],
            ["query_memory_candidates.id"],
            name=op.f("fk_query_memory_embeddings_query_memory_candidate_id_query_memory_candidates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_query_memory_embeddings_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_query_memory_embeddings")),
        sa.UniqueConstraint(
            "query_memory_candidate_id",
            name=op.f("uq_query_memory_embeddings_query_memory_candidate_id"),
        ),
    )
    op.create_index(
        op.f("ix_query_memory_embeddings_database_connection_id"),
        "query_memory_embeddings",
        ["database_connection_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_embeddings_query_memory_candidate_id"),
        "query_memory_embeddings",
        ["query_memory_candidate_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_embeddings_workspace_id"),
        "query_memory_embeddings",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop query memory embedding storage."""

    op.drop_index(
        op.f("ix_query_memory_embeddings_workspace_id"),
        table_name="query_memory_embeddings",
    )
    op.drop_index(
        op.f("ix_query_memory_embeddings_query_memory_candidate_id"),
        table_name="query_memory_embeddings",
    )
    op.drop_index(
        op.f("ix_query_memory_embeddings_database_connection_id"),
        table_name="query_memory_embeddings",
    )
    op.drop_table("query_memory_embeddings")
    op.execute("DROP TYPE IF EXISTS query_memory_embedding_status")
