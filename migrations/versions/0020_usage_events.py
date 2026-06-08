"""create usage events

Revision ID: 0020_usage_events
Revises: 0019_invitation_active_idx
Create Date: 2026-06-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0020_usage_events"
down_revision: str | None = "0019_invitation_active_idx"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create workspace-scoped usage event storage for metrics."""

    if op.get_bind().dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.create_table(
        "usage_events",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("chat_session_id", sa.Uuid(), nullable=True),
        sa.Column("llm_provider_connection_id", sa.Uuid(), nullable=True),
        sa.Column("database_connection_id", sa.Uuid(), nullable=True),
        sa.Column("model", sa.String(length=200), nullable=True),
        sa.Column(
            "operation_type",
            sa.Enum(
                "sql_generation",
                "answer_synthesis",
                "llm_judge",
                "visualization_planner",
                "embedding",
                name="usage_operation_type",
            ),
            nullable=False,
        ),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("succeeded", "failed", "skipped", name="usage_event_status"),
            nullable=False,
        ),
        sa.Column("error_code", sa.String(length=120), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column(
            "id",
            sa.Uuid(),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["chat_session_id"],
            ["chat_sessions.id"],
            name=op.f("fk_usage_events_chat_session_id_chat_sessions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name=op.f("fk_usage_events_database_connection_id_database_connections"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["llm_provider_connection_id"],
            ["llm_provider_connections.id"],
            name=op.f("fk_usage_events_llm_provider_connection_id_llm_provider_connections"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_usage_events_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_usage_events_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_usage_events")),
    )
    op.create_index(op.f("ix_usage_events_chat_session_id"), "usage_events", ["chat_session_id"])
    op.create_index(
        op.f("ix_usage_events_database_connection_id"),
        "usage_events",
        ["database_connection_id"],
    )
    op.create_index(
        op.f("ix_usage_events_llm_provider_connection_id"),
        "usage_events",
        ["llm_provider_connection_id"],
    )
    op.create_index(op.f("ix_usage_events_model"), "usage_events", ["model"])
    op.create_index(
        op.f("ix_usage_events_operation_type"),
        "usage_events",
        ["operation_type"],
    )
    op.create_index(op.f("ix_usage_events_status"), "usage_events", ["status"])
    op.create_index(op.f("ix_usage_events_user_id"), "usage_events", ["user_id"])
    op.create_index(op.f("ix_usage_events_workspace_id"), "usage_events", ["workspace_id"])


def downgrade() -> None:
    """Drop workspace-scoped usage event storage."""

    op.drop_index(op.f("ix_usage_events_workspace_id"), table_name="usage_events")
    op.drop_index(op.f("ix_usage_events_user_id"), table_name="usage_events")
    op.drop_index(op.f("ix_usage_events_status"), table_name="usage_events")
    op.drop_index(op.f("ix_usage_events_operation_type"), table_name="usage_events")
    op.drop_index(op.f("ix_usage_events_model"), table_name="usage_events")
    op.drop_index(
        op.f("ix_usage_events_llm_provider_connection_id"),
        table_name="usage_events",
    )
    op.drop_index(
        op.f("ix_usage_events_database_connection_id"),
        table_name="usage_events",
    )
    op.drop_index(op.f("ix_usage_events_chat_session_id"), table_name="usage_events")
    op.drop_table("usage_events")
    sa.Enum(name="usage_event_status").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="usage_operation_type").drop(op.get_bind(), checkfirst=True)
