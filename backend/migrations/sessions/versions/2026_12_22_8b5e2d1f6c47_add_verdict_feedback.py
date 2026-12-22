"""add verdict feedback

Revision ID: 8b5e2d1f6c47
Revises: fdf593c5c748
Create Date: 2026-12-22 23:00:00.000000

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '8b5e2d1f6c47'
down_revision: str | Sequence[str] | None = 'fdf593c5c748'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The KB passages the verdict cited (at most 10 IDs of 36 characters, comma-separated), so a
    # Helpful or Wrong click can be passed on to the KB. Empty when it cited none.
    op.add_column("verdicts", sa.Column("kb_chunk_ids", sa.String(400), nullable=True))
    # The founder's Helpful or Wrong on the whole answer, and when they chose it. The note is not
    # kept here; it goes to the KB only, with personal details removed. These sit on the verdict
    # row, so the DPDP deletion job already removes them with it.
    op.add_column("verdicts", sa.Column("feedback", sa.String(10), nullable=True))
    op.add_column("verdicts", sa.Column("feedback_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_verdicts_feedback", "verdicts", "feedback IS NULL OR feedback IN ('helpful', 'wrong')"
    )


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
