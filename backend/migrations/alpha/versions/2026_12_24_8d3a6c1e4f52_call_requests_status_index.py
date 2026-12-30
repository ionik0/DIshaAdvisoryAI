"""index call_requests by status for the admin Calls queue

Revision ID: 8d3a6c1e4f52
Revises: 5b9e1f3c7d20
Create Date: 2026-12-24 20:00:00

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = '8d3a6c1e4f52'
down_revision: str | Sequence[str] | None = '5b9e1f3c7d20'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The admin Calls queue reads open requests oldest first, and closed ones by when they closed
    # (admin slice 3, ANSWERS 129-130); without this index each page would scan the whole table.
    op.create_index("ix_call_requests_status", "call_requests", ["status", "created_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
