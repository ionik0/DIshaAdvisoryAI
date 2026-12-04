"""create allowance usage

Revision ID: d20e706d7292
Revises: c487ebb059bc
Create Date: 2026-12-03 06:00:49.611487

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'd20e706d7292'
down_revision: str | Sequence[str] | None = 'c487ebb059bc'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # How many of each allowance a founder used in one period (a week for Free, Monday to Sunday
    # India time). One row per founder, kind and period; the primary key also serves every lookup.
    op.create_table(
        "allowance_usage",
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("used", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "kind", "period_start", name="pk_allowance_usage"),
        sa.CheckConstraint(
            "kind IN ('board_session', 'deep_research', 'quick_task')",
            name="ck_allowance_usage_kind",
        ),
        sa.CheckConstraint("used >= 0", name="ck_allowance_usage_used"),
    )


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
