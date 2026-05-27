"""make workspace slug index non unique

Revision ID: 0009_workspace_slug_non_unique
Revises: 0008_email_verification
Create Date: 2026-05-27
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0009_workspace_slug_non_unique"
down_revision: str | None = "0008_email_verification"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Allow different users to create workspaces with the same slug."""

    op.drop_index(op.f("ix_workspaces_slug"), table_name="workspaces")
    op.create_index(op.f("ix_workspaces_slug"), "workspaces", ["slug"], unique=False)


def downgrade() -> None:
    """Restore the previous global unique workspace slug index."""

    op.drop_index(op.f("ix_workspaces_slug"), table_name="workspaces")
    op.create_index(op.f("ix_workspaces_slug"), "workspaces", ["slug"], unique=True)
