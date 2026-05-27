"""add groq llm provider

Revision ID: 0007_add_groq_llm_provider
Revises: 0006_create_database_connections
Create Date: 2026-05-27
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0007_add_groq_llm_provider"
down_revision: str | None = "0006_create_database_connections"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add Groq to the persisted LLM provider enum."""

    op.execute("ALTER TYPE llm_provider_type ADD VALUE IF NOT EXISTS 'groq'")


def downgrade() -> None:
    """Leave Groq enum values in place on downgrade."""

    pass
