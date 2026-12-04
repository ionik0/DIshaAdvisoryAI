"""add verdict summary

Revision ID: fdf593c5c748
Revises: 55c8354ea360
Create Date: 2026-12-03 20:52:10.677538

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'fdf593c5c748'
down_revision: str | Sequence[str] | None = '55c8354ea360'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A short summary of each verdict, used as the "rolling window" for later questions in the
    # same session (docs/BOARD.md). Nullable, so it only adds.
    op.add_column("verdicts", sa.Column("summary", sa.String(600), nullable=True))


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
