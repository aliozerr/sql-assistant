"""add server defaults to query memory NOT NULL json columns

Revision ID: 0027_qmc_json_defaults
Revises: 0026_user_login_throttle
Create Date: 2026-06-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0027_qmc_json_defaults"
down_revision: str | None = "0026_user_login_throttle"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_OBJECT_DEFAULT_COLUMNS = (
    "generation_metadata_json",
    "execution_metadata_json",
    "review_metadata_json",
)


def upgrade() -> None:
    """Give NOT NULL JSON payload columns a server default.

    The models supply a Python-side ``default``, so ORM inserts are unaffected;
    this protects raw/data-migration inserts (e.g. backfills) that would
    otherwise violate NOT NULL with no server-side default.
    """

    for column in _OBJECT_DEFAULT_COLUMNS:
        op.alter_column(
            "query_memory_candidates",
            column,
            existing_type=sa.JSON(),
            existing_nullable=False,
            server_default=sa.text("'{}'"),
        )
    op.alter_column(
        "query_memory_embeddings",
        "embedding_json",
        existing_type=sa.JSON(),
        existing_nullable=False,
        server_default=sa.text("'[]'"),
    )


def downgrade() -> None:
    """Drop the server defaults from the query memory JSON columns."""

    for column in _OBJECT_DEFAULT_COLUMNS:
        op.alter_column(
            "query_memory_candidates",
            column,
            existing_type=sa.JSON(),
            existing_nullable=False,
            server_default=None,
        )
    op.alter_column(
        "query_memory_embeddings",
        "embedding_json",
        existing_type=sa.JSON(),
        existing_nullable=False,
        server_default=None,
    )
