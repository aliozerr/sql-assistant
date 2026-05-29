"""create query memory candidates

Revision ID: 0011_query_memory_candidates
Revises: 0010_create_chat_messages
Create Date: 2026-05-29
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0011_query_memory_candidates"
down_revision: str | None = "0010_create_chat_messages"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create query memory candidates captured from successful chat queries."""

    op.create_table(
        "query_memory_candidates",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("database_connection_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=True),
        sa.Column("chat_session_id", sa.Uuid(), nullable=True),
        sa.Column("user_message_id", sa.Uuid(), nullable=True),
        sa.Column("assistant_message_id", sa.Uuid(), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "candidate",
                "approved",
                "rejected",
                name="query_memory_candidate_status",
            ),
            nullable=False,
        ),
        sa.Column("question", sa.String(length=12000), nullable=False),
        sa.Column("sql", sa.String(length=12000), nullable=False),
        sa.Column("sql_hash", sa.String(length=64), nullable=False),
        sa.Column("answer", sa.String(length=12000), nullable=False),
        sa.Column(
            "database_provider_type",
            postgresql.ENUM(
                "postgresql",
                "mysql",
                "mssql",
                "sqlite",
                name="database_provider_type",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("schema_hash", sa.String(length=64), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("generation_metadata_json", sa.JSON(), nullable=False),
        sa.Column("execution_metadata_json", sa.JSON(), nullable=False),
        sa.Column("review_metadata_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["assistant_message_id"],
            ["chat_messages.id"],
            name=op.f("fk_query_memory_candidates_assistant_message_id_chat_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["chat_session_id"],
            ["chat_sessions.id"],
            name=op.f("fk_query_memory_candidates_chat_session_id_chat_sessions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["database_connection_id"],
            ["database_connections.id"],
            name=op.f("fk_query_memory_candidates_database_connection_id_database_connections"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_query_memory_candidates_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["user_message_id"],
            ["chat_messages.id"],
            name=op.f("fk_query_memory_candidates_user_message_id_chat_messages"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_query_memory_candidates_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_query_memory_candidates")),
    )
    op.create_index(
        op.f("ix_query_memory_candidates_assistant_message_id"),
        "query_memory_candidates",
        ["assistant_message_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_candidates_chat_session_id"),
        "query_memory_candidates",
        ["chat_session_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_candidates_database_connection_id"),
        "query_memory_candidates",
        ["database_connection_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_candidates_schema_hash"),
        "query_memory_candidates",
        ["schema_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_candidates_sql_hash"),
        "query_memory_candidates",
        ["sql_hash"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_candidates_user_id"),
        "query_memory_candidates",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_candidates_user_message_id"),
        "query_memory_candidates",
        ["user_message_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_query_memory_candidates_workspace_id"),
        "query_memory_candidates",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop query memory candidate table."""

    op.drop_index(
        op.f("ix_query_memory_candidates_workspace_id"),
        table_name="query_memory_candidates",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_user_message_id"),
        table_name="query_memory_candidates",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_user_id"),
        table_name="query_memory_candidates",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_sql_hash"),
        table_name="query_memory_candidates",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_schema_hash"),
        table_name="query_memory_candidates",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_database_connection_id"),
        table_name="query_memory_candidates",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_chat_session_id"),
        table_name="query_memory_candidates",
    )
    op.drop_index(
        op.f("ix_query_memory_candidates_assistant_message_id"),
        table_name="query_memory_candidates",
    )
    op.drop_table("query_memory_candidates")
