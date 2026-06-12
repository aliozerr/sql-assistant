"""backfill query memory question hash and enforce NOT NULL

Revision ID: 0025_qmc_qhash_not_null
Revises: 0024_email_verify_attempts
Create Date: 2026-06-12
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0025_qmc_qhash_not_null"
down_revision: str | None = "0024_email_verify_attempts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _question_hash(question: str) -> str:
    """Replicate ``hash_query_memory_question`` (inlined to freeze the rule)."""

    normalized_question = " ".join((question or "").strip().split()).casefold()
    return hashlib.sha256(normalized_question.encode("utf-8")).hexdigest()


def upgrade() -> None:
    """Backfill legacy NULL question hashes, then make the column NOT NULL.

    Pre-0017 rows were created with a NULL ``question_hash``; because NULLs are
    distinct in a unique constraint they escape the dedupe natural key. Backfill
    them with the same normalization the application uses, then enforce NOT NULL
    so the DB-level guarantee holds for every row.
    """

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, question FROM query_memory_candidates WHERE question_hash IS NULL"
        )
    ).fetchall()
    for candidate_id, question in rows:
        bind.execute(
            sa.text(
                "UPDATE query_memory_candidates "
                "SET question_hash = :question_hash WHERE id = :id"
            ),
            {"question_hash": _question_hash(question), "id": candidate_id},
        )

    op.alter_column(
        "query_memory_candidates",
        "question_hash",
        existing_type=sa.String(length=64),
        nullable=False,
    )


def downgrade() -> None:
    """Allow query memory question hash to be NULL again."""

    op.alter_column(
        "query_memory_candidates",
        "question_hash",
        existing_type=sa.String(length=64),
        nullable=True,
    )
