"""add pgvector storage for query memory embeddings

Revision ID: 0015_embedding_vectors
Revises: 0014_query_memory_embeddings
Create Date: 2026-06-01
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0015_embedding_vectors"
down_revision: str | None = "0014_query_memory_embeddings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add nullable pgvector storage while preserving JSON fallback embeddings."""

    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("ALTER TABLE query_memory_embeddings ADD COLUMN embedding_vector vector")


def downgrade() -> None:
    """Drop pgvector storage for query memory embeddings."""

    op.execute("ALTER TABLE query_memory_embeddings DROP COLUMN IF EXISTS embedding_vector")
