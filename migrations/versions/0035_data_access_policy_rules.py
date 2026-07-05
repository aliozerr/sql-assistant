"""add table/column data access policy rules

Revision ID: 0035_data_access_policies
Revises: 0034_conn_member_access
Create Date: 2026-07-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0035_data_access_policies"
down_revision: str | None = "0034_conn_member_access"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RULE_TYPE_ENUM = sa.Enum(
    "deny_table",
    "deny_column",
    name="data_access_policy_rule_type",
)

# The column reuses the explicitly created type; create_type=False stops
# create_table from emitting a second CREATE TYPE for it.
_RULE_TYPE_COLUMN_ENUM = postgresql.ENUM(
    "deny_table",
    "deny_column",
    name="data_access_policy_rule_type",
    create_type=False,
)


def upgrade() -> None:
    """Create the deny-based table/column policy rule table.

    Connections without rules keep today's behavior, so the upgrade is
    backward compatible and needs no data backfill. ``column_name`` uses the
    empty string (never NULL) for table rules so the uniqueness constraint
    covers both rule types.
    """

    _RULE_TYPE_ENUM.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "data_access_policy_rules",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("database_connection_id", sa.Uuid(), nullable=False),
        sa.Column(
            "rule_type",
            _RULE_TYPE_COLUMN_ENUM,
            nullable=False,
        ),
        sa.Column("table_name", sa.String(length=255), nullable=False),
        sa.Column(
            "column_name",
            sa.String(length=255),
            nullable=False,
            server_default="",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name="fk_data_access_policy_rules_workspace_id_workspaces",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name="fk_data_access_policy_rules_connection_id_connections",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_data_access_policy_rules"),
        sa.UniqueConstraint(
            "database_connection_id",
            "rule_type",
            "table_name",
            "column_name",
            name="uq_data_access_policy_rules_connection_rule_table_column",
        ),
    )
    op.create_index(
        "ix_data_access_policy_rules_workspace_id",
        "data_access_policy_rules",
        ["workspace_id"],
    )
    op.create_index(
        "ix_data_access_policy_rules_database_connection_id",
        "data_access_policy_rules",
        ["database_connection_id"],
    )


def downgrade() -> None:
    """Drop the policy rule table and its enum type."""

    op.drop_index(
        "ix_data_access_policy_rules_database_connection_id",
        table_name="data_access_policy_rules",
    )
    op.drop_index(
        "ix_data_access_policy_rules_workspace_id",
        table_name="data_access_policy_rules",
    )
    op.drop_table("data_access_policy_rules")
    _RULE_TYPE_ENUM.drop(op.get_bind(), checkfirst=True)
