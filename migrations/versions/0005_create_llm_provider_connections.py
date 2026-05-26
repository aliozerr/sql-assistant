"""create llm provider connections

Revision ID: 0005_create_llm_provider_connections
Revises: 0004_create_audit_logs
Create Date: 2026-05-25
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_create_llm_provider_connections"
down_revision: str | None = "0004_create_audit_logs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create workspace-scoped LLM provider connection table."""

    llm_provider_type = sa.Enum(
        "openai",
        "anthropic",
        "google",
        "openai_compatible",
        name="llm_provider_type",
    )

    op.create_table(
        "llm_provider_connections",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("provider_type", llm_provider_type, nullable=False),
        sa.Column("encrypted_api_key", sa.String(length=2048), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=True),
        sa.Column("default_model", sa.String(length=200), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_llm_provider_connections_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_provider_connections")),
        sa.UniqueConstraint(
            "workspace_id",
            "name",
            name="uq_llm_provider_connections_workspace_id_name",
        ),
    )
    op.create_index(
        op.f("ix_llm_provider_connections_workspace_id"),
        "llm_provider_connections",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop workspace-scoped LLM provider connection table."""

    op.drop_index(
        op.f("ix_llm_provider_connections_workspace_id"),
        table_name="llm_provider_connections",
    )
    op.drop_table("llm_provider_connections")
    sa.Enum(name="llm_provider_type").drop(op.get_bind(), checkfirst=True)
