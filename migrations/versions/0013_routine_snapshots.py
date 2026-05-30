"""create database routine snapshots

Revision ID: 0013_routine_snapshots
Revises: 0012_schema_snapshots
Create Date: 2026-05-30
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013_routine_snapshots"
down_revision: str | None = "0012_schema_snapshots"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create cached routine snapshot table for database connections."""

    op.create_table(
        "database_routine_snapshots",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("database_connection_id", sa.Uuid(), nullable=False),
        sa.Column("routine_hash", sa.String(length=64), nullable=False),
        sa.Column("routine_count", sa.Integer(), nullable=False),
        sa.Column("routines_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name=op.f("fk_database_routine_snapshots_database_connection_id_database_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_database_routine_snapshots_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_database_routine_snapshots")),
    )
    op.create_index(
        op.f("ix_database_routine_snapshots_database_connection_id"),
        "database_routine_snapshots",
        ["database_connection_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_database_routine_snapshots_routine_hash"),
        "database_routine_snapshots",
        ["routine_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_database_routine_snapshots_workspace_id"),
        "database_routine_snapshots",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop cached routine snapshot table."""

    op.drop_index(
        op.f("ix_database_routine_snapshots_workspace_id"),
        table_name="database_routine_snapshots",
    )
    op.drop_index(
        op.f("ix_database_routine_snapshots_routine_hash"),
        table_name="database_routine_snapshots",
    )
    op.drop_index(
        op.f("ix_database_routine_snapshots_database_connection_id"),
        table_name="database_routine_snapshots",
    )
    op.drop_table("database_routine_snapshots")
