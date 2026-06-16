"""add saved reports

Revision ID: 0029_saved_reports
Revises: 0028_add_local_llm_provider
Create Date: 2026-06-15
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0029_saved_reports"
down_revision: str | None = "0028_add_local_llm_provider"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create the saved_reports table."""

    op.create_table(
        "saved_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("database_connection_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("question", sa.String(length=2000), nullable=False),
        sa.Column("generated_sql", sa.Text(), nullable=False),
        sa.Column("sql_hash", sa.String(length=128), nullable=True),
        sa.Column("visualization_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_saved_reports_workspace_id_workspaces",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by_user_id"],
            ["users.id"],
            name="fk_saved_reports_created_by_user_id_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name="fk_saved_reports_database_connection_id_database_connections",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_saved_reports"),
        sa.UniqueConstraint(
            "workspace_id", "name", name="uq_saved_reports_workspace_id_name"
        ),
    )
    op.create_index(
        "ix_saved_reports_workspace_id", "saved_reports", ["workspace_id"]
    )
    op.create_index(
        "ix_saved_reports_database_connection_id",
        "saved_reports",
        ["database_connection_id"],
    )


def downgrade() -> None:
    """Drop the saved_reports table."""

    op.drop_index("ix_saved_reports_database_connection_id", table_name="saved_reports")
    op.drop_index("ix_saved_reports_workspace_id", table_name="saved_reports")
    op.drop_table("saved_reports")
