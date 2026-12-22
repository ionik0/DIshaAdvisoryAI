"""index deleted_at on businesses and users

Revision ID: 3b8d0f6e2a19
Revises: 7c3e91a2d5f4
Create Date: 2026-12-21 12:00:00.000000

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = '3b8d0f6e2a19'
down_revision: str | Sequence[str] | None = '7c3e91a2d5f4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The DPDP deletion job finds businesses and accounts deleted more than 30 days ago
    # (privacy feature, rule 36). Oracle leaves NULLs out of these indexes, so they stay small:
    # only deleted rows are in them.
    op.create_index("ix_businesses_deleted", "businesses", ["deleted_at"])
    op.create_index("ix_users_deleted", "users", ["deleted_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
