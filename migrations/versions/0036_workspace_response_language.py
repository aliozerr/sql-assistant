"""add workspace response_language setting

Revision ID: 0036_workspace_response_lang
Revises: 0035_data_access_policies
Create Date: 2026-07-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0036_workspace_response_lang"
down_revision: str | None = "0035_data_access_policies"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_RESPONSE_LANGUAGE_ENUM = sa.Enum(
    "auto",
    "tr",
    "en",
    name="response_language",
)

# The column reuses the explicitly created type; create_type=False stops
# add_column from emitting a second CREATE TYPE for it.
_RESPONSE_LANGUAGE_COLUMN_ENUM = postgresql.ENUM(
    "auto",
    "tr",
    "en",
    name="response_language",
    create_type=False,
)


def upgrade() -> None:
    """Add the workspace response-language setting, defaulting to ``auto``.

    Existing workspaces get ``auto`` (mirror the user's question language), so
    the upgrade is backward compatible and needs no data backfill.
    """

    _RESPONSE_LANGUAGE_ENUM.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "workspaces",
        sa.Column(
            "response_language",
            _RESPONSE_LANGUAGE_COLUMN_ENUM,
            nullable=False,
            server_default="auto",
        ),
    )


def downgrade() -> None:
    """Drop the response-language column and its enum type."""

    op.drop_column("workspaces", "response_language")
    _RESPONSE_LANGUAGE_ENUM.drop(op.get_bind(), checkfirst=True)
