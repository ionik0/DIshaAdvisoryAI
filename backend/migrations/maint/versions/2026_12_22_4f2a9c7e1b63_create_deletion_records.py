"""create deletion_records

Revision ID: 4f2a9c7e1b63
Revises:
Create Date: 2026-12-22 21:00:00.000000

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '4f2a9c7e1b63'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One row for each business or account the DPDP job removed for good. It lives here, not
    # in Alpha, so restoring Alpha (or the KB) from an older backup can't erase it; after any
    # restore, the privacy job's "reapply" command removes everything listed here again. It
    # holds an ID, its kind and the date only: no name, no text, nothing about the person.
    op.create_table(
        "deletion_records",
        # A business ID (32 hex) or a Clerk user ID (user_...). Both are never reused.
        sa.Column("subject_id", sa.String(64), primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("removed_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('business', 'account')", name="ck_deletion_records_kind"),
    )


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
