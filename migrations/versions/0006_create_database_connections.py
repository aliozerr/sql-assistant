"""create database connections

Revision ID: 0006_create_database_connections
Revises: 0005_create_llm_provider_connections
Create Date: 2026-05-26
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_create_database_connections"
down_revision: str | None = "0005_create_llm_provider_connections"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create workspace-scoped database connection table."""

    database_provider_type = sa.Enum(
        "postgresql",
        "mysql",
        "mssql",
        "sqlite",
        name="database_provider_type",
    )

    op.create_table(
        "database_connections",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("provider_type", database_provider_type, nullable=False),
        sa.Column("host", sa.String(length=255), nullable=True),
        sa.Column("port", sa.Integer(), nullable=True),
        sa.Column("database_name", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=True),
        sa.Column("encrypted_password", sa.String(length=2048), nullable=True),
        sa.Column("ssl_mode", sa.String(length=80), nullable=True),
        sa.Column("connection_options_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_database_connections_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_database_connections")),
        sa.UniqueConstraint(
            "workspace_id",
            "name",
            name="uq_database_connections_workspace_id_name",
        ),
    )
    op.create_index(
        op.f("ix_database_connections_workspace_id"),
        "database_connections",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop workspace-scoped database connection table."""

    op.drop_index(
        op.f("ix_database_connections_workspace_id"),
        table_name="database_connections",
    )
    op.drop_table("database_connections")
    sa.Enum(name="database_provider_type").drop(op.get_bind(), checkfirst=True)
