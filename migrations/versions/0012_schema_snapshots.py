"""create database schema snapshots

Revision ID: 0012_schema_snapshots
Revises: 0011_query_memory_candidates
Create Date: 2026-05-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_schema_snapshots"
down_revision: str | None = "0011_query_memory_candidates"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create cached schema snapshot table for database connections."""

    op.create_table(
        "database_schema_snapshots",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("database_connection_id", sa.Uuid(), nullable=False),
        sa.Column("schema_hash", sa.String(length=64), nullable=False),
        sa.Column("table_count", sa.Integer(), nullable=False),
        sa.Column("schema_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name=op.f("fk_database_schema_snapshots_database_connection_id_database_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_database_schema_snapshots_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_database_schema_snapshots")),
    )
    op.create_index(
        op.f("ix_database_schema_snapshots_database_connection_id"),
        "database_schema_snapshots",
        ["database_connection_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_database_schema_snapshots_schema_hash"),
        "database_schema_snapshots",
        ["schema_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_database_schema_snapshots_workspace_id"),
        "database_schema_snapshots",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop cached schema snapshot table."""

    op.drop_index(
        op.f("ix_database_schema_snapshots_workspace_id"),
        table_name="database_schema_snapshots",
    )
    op.drop_index(
        op.f("ix_database_schema_snapshots_schema_hash"),
        table_name="database_schema_snapshots",
    )
    op.drop_index(
        op.f("ix_database_schema_snapshots_database_connection_id"),
        table_name="database_schema_snapshots",
    )
    op.drop_table("database_schema_snapshots")
