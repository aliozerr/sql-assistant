"""create chat message feedback

Revision ID: 0016_chat_message_feedback
Revises: 0015_embedding_vectors
Create Date: 2026-06-02
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0016_chat_message_feedback"
down_revision: str | None = "0015_embedding_vectors"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Create explicit user feedback table for assistant messages."""

    op.create_table(
        "chat_message_feedback",
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("chat_session_id", sa.Uuid(), nullable=False),
        sa.Column("chat_message_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column(
            "rating",
            sa.Enum(
                "positive",
                "negative",
                "neutral",
                name="chat_message_feedback_rating",
            ),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=120), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["chat_message_id"],
            ["chat_messages.id"],
            name=op.f("fk_chat_message_feedback_chat_message_id_chat_messages"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["chat_session_id"],
            ["chat_sessions.id"],
            name=op.f("fk_chat_message_feedback_chat_session_id_chat_sessions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_chat_message_feedback_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["workspace_id"],
            ["workspaces.id"],
            name=op.f("fk_chat_message_feedback_workspace_id_workspaces"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chat_message_feedback")),
        sa.UniqueConstraint(
            "chat_message_id",
            "user_id",
            name="uq_chat_message_feedback_chat_message_id_user_id",
        ),
    )
    op.create_index(
        op.f("ix_chat_message_feedback_chat_message_id"),
        "chat_message_feedback",
        ["chat_message_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chat_message_feedback_chat_session_id"),
        "chat_message_feedback",
        ["chat_session_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chat_message_feedback_user_id"),
        "chat_message_feedback",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_chat_message_feedback_workspace_id"),
        "chat_message_feedback",
        ["workspace_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop explicit chat message feedback table."""

    op.drop_index(
        op.f("ix_chat_message_feedback_workspace_id"),
        table_name="chat_message_feedback",
    )
    op.drop_index(
        op.f("ix_chat_message_feedback_user_id"),
        table_name="chat_message_feedback",
    )
    op.drop_index(
        op.f("ix_chat_message_feedback_chat_session_id"),
        table_name="chat_message_feedback",
    )
    op.drop_index(
        op.f("ix_chat_message_feedback_chat_message_id"),
        table_name="chat_message_feedback",
    )
    op.drop_table("chat_message_feedback")
    sa.Enum(name="chat_message_feedback_rating").drop(op.get_bind(), checkfirst=True)
