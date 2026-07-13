"""add product_signals table and workspace improvement_telemetry_enabled

Revision ID: 0038_product_signals
Revises: 0037_platform_auditor_role
Create Date: 2026-07-13

Adds a small privacy-safe telemetry surface for product improvement:

* ``product_signals`` stores one row per captured signal (edited-SQL pair,
  repair pair, clarification outcome, follow-up chip click, chart override,
  or policy denial) with a workspace-scoped foreign key, an optional user
  foreign key (nullable + ``SET NULL`` so a deleted user still leaves the
  metadata), a ``signal_type`` enum, and a JSON payload validated per type
  by the service layer.
* ``workspaces.improvement_telemetry_enabled`` is the workspace-level opt-out
  (default true) that gates every signal write. When it is ``false`` the
  service records nothing at all.

Enum handling follows the migration playbook: the type is created explicitly
and the column reuses it with ``create_type=False`` so ``create_table`` does
not emit a second ``CREATE TYPE``.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0038_product_signals"
down_revision: str | None = "0037_platform_auditor_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_PRODUCT_SIGNAL_TYPE_ENUM = sa.Enum(
    "sql_edit_pair",
    "clarification_outcome",
    "followup_chip_click",
    "chart_override",
    "repair_pair",
    "policy_denial",
    name="product_signal_type",
)

# The column reuses the explicitly created type; create_type=False stops
# create_table from emitting a second CREATE TYPE for it.
_PRODUCT_SIGNAL_TYPE_COLUMN_ENUM = postgresql.ENUM(
    "sql_edit_pair",
    "clarification_outcome",
    "followup_chip_click",
    "chart_override",
    "repair_pair",
    "policy_denial",
    name="product_signal_type",
    create_type=False,
)


def upgrade() -> None:
    """Add the product_signals table and the workspace opt-out flag."""

    op.add_column(
        "workspaces",
        sa.Column(
            "improvement_telemetry_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    _PRODUCT_SIGNAL_TYPE_ENUM.create(op.get_bind(), checkfirst=True)
    op.create_table(
        "product_signals",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "workspace_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("workspaces.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "signal_type",
            _PRODUCT_SIGNAL_TYPE_COLUMN_ENUM,
            nullable=False,
        ),
        sa.Column(
            "payload_json",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )
    op.create_index(
        "ix_product_signals_workspace_id",
        "product_signals",
        ["workspace_id"],
    )
    op.create_index(
        "ix_product_signals_user_id",
        "product_signals",
        ["user_id"],
    )
    op.create_index(
        "ix_product_signals_signal_type",
        "product_signals",
        ["signal_type"],
    )
    op.create_index(
        "ix_product_signals_created_at",
        "product_signals",
        ["created_at"],
    )


def downgrade() -> None:
    """Drop the product_signals table and the workspace opt-out flag."""

    op.drop_index("ix_product_signals_created_at", table_name="product_signals")
    op.drop_index("ix_product_signals_signal_type", table_name="product_signals")
    op.drop_index("ix_product_signals_user_id", table_name="product_signals")
    op.drop_index("ix_product_signals_workspace_id", table_name="product_signals")
    op.drop_table("product_signals")
    _PRODUCT_SIGNAL_TYPE_ENUM.drop(op.get_bind(), checkfirst=True)
    op.drop_column("workspaces", "improvement_telemetry_enabled")
