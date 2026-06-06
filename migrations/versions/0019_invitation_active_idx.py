"""add active invitation uniqueness guard

Revision ID: 0019_invitation_active_idx
Revises: 0018_workspace_invitations
Create Date: 2026-06-06
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019_invitation_active_idx"
down_revision: str | None = "0018_workspace_invitations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Prevent more than one pending invitation per workspace email."""

    op.execute(
        sa.text(
            """
            UPDATE workspace_invitations
            SET revoked_at = expires_at
            WHERE accepted_at IS NULL
              AND revoked_at IS NULL
              AND expires_at <= CURRENT_TIMESTAMP
            """
        )
    )
    op.create_index(
        "uq_workspace_invitations_active_email",
        "workspace_invitations",
        ["workspace_id", "email"],
        unique=True,
        postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
        sqlite_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"),
    )


def downgrade() -> None:
    """Drop active invitation uniqueness guard."""

    op.drop_index(
        "uq_workspace_invitations_active_email",
        table_name="workspace_invitations",
    )
