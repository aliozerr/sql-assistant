"""add per-connection member access control

Revision ID: 0034_conn_member_access
Revises: 0033_add_followup_usage_op
Create Date: 2026-07-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0034_conn_member_access"
down_revision: str | None = "0033_add_followup_usage_op"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the restriction marker and the member access grant table.

    ``access_restricted`` defaults to ``false`` for every existing and future
    connection, so the upgrade is backward compatible: unrestricted connections
    keep behaving as "every member may access". No data backfill is required.
    """

    op.add_column(
        "database_connections",
        sa.Column(
            "access_restricted",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    op.create_table(
        "database_connection_member_access",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("database_connection_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_database_connection_member_access_workspace_id_workspaces",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name="fk_database_connection_member_access_connection_id_connections",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_database_connection_member_access_user_id_users",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_database_connection_member_access"),
        sa.UniqueConstraint(
            "database_connection_id",
            "user_id",
            name="uq_database_connection_member_access_connection_id_user_id",
        ),
    )
    op.create_index(
        "ix_database_connection_member_access_workspace_id",
        "database_connection_member_access",
        ["workspace_id"],
    )
    op.create_index(
        "ix_database_connection_member_access_database_connection_id",
        "database_connection_member_access",
        ["database_connection_id"],
    )
    op.create_index(
        "ix_database_connection_member_access_user_id",
        "database_connection_member_access",
        ["user_id"],
    )


def downgrade() -> None:
    """Drop the member access grant table and the restriction marker."""

    op.drop_index(
        "ix_database_connection_member_access_user_id",
        table_name="database_connection_member_access",
    )
    op.drop_index(
        "ix_database_connection_member_access_database_connection_id",
        table_name="database_connection_member_access",
    )
    op.drop_index(
        "ix_database_connection_member_access_workspace_id",
        table_name="database_connection_member_access",
    )
    op.drop_table("database_connection_member_access")
    op.drop_column("database_connections", "access_restricted")
