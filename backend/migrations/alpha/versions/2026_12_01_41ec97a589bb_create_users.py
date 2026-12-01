"""create users

Revision ID: 41ec97a589bb
Revises: 
Create Date: 2026-12-01 14:48:50.758834

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '41ec97a589bb'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One row per founder, keyed by the Clerk user ID. No name, email or phone: Clerk holds
    # those (DPDP data minimisation). deleted_at is set instead of removing the row (Rule 0).
    op.create_table(
        "users",
        sa.Column("user_id", sa.String(64), primary_key=True),
        # TIMESTAMP, not DateTime: on Oracle, DateTime becomes DATE, which loses the time zone.
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("SYSTIMESTAMP"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
