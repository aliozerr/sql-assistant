"""add platform_auditor role to platform_role enum

Revision ID: 0037_platform_auditor_role
Revises: 0036_workspace_response_lang
Create Date: 2026-07-12

Adds the read-only ``platform_auditor`` value to the existing ``platform_role``
enum, following the ``ALTER TYPE ... ADD VALUE IF NOT EXISTS`` precedent set by
0007/0028. No new column is added: platform-level audit entries already fit the
schema because ``audit_logs.workspace_id`` is nullable, so a console action that
targets a user with no workspace context records cleanly without a migration.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0037_platform_auditor_role"
down_revision: str | None = "0036_workspace_response_lang"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Add the read-only ``platform_auditor`` value to the platform role enum."""

    op.execute("ALTER TYPE platform_role ADD VALUE IF NOT EXISTS 'platform_auditor'")


def downgrade() -> None:
    """Leave the ``platform_auditor`` enum value in place on downgrade.

    Postgres cannot drop a single enum value without rebuilding the type, and a
    value that no row uses is harmless, so the downgrade is a documented no-op
    (matching the 0007/0028 precedent).
    """

    pass
