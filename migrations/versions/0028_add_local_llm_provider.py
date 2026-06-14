"""add local llm provider

Revision ID: 0028_add_local_llm_provider
Revises: 0027_qmc_json_defaults
Create Date: 2026-06-14
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0028_add_local_llm_provider"
down_revision: str | None = "0027_qmc_json_defaults"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the local model option to the persisted LLM provider enum."""

    op.execute("ALTER TYPE llm_provider_type ADD VALUE IF NOT EXISTS 'local'")


def downgrade() -> None:
    """Leave the local enum value in place on downgrade."""

    pass
