"""documents message

Revision ID: 89bea774bb15
Revises: 1fcd6b19693c
Create Date: 2026-12-23 23:30:00

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '89bea774bb15'
down_revision: str | Sequence[str] | None = '1fcd6b19693c'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Why a file could not be read, as the KB wrote it for the founder (for example "The PDF is
    # password-protected. Upload an unlocked copy."). At most 300 characters (the Oracle dialect
    # writes VARCHAR2(300 CHAR), so it counts characters, not bytes). NULL for every other status.
    op.add_column("documents", sa.Column("message", sa.String(300), nullable=True))


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
