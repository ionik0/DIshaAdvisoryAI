"""allowance_usage.carried_in: sessions carried into a period from the one before (Pro)

Revision ID: 2c9f4a7e1b63
Revises: 8d3a6c1e4f52
Create Date: 2026-12-25 16:00:00

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '2c9f4a7e1b63'
down_revision: str | Sequence[str] | None = '8d3a6c1e4f52'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Pro: up to 10 (monthly) or 15 (yearly) unused sessions of last month are added to this
    # month (docs/ANSWERS.md, row 144). The number is fixed when the month's first session is
    # taken, so the month's limit never changes afterwards. Existing rows get 0: nothing was
    # carried before this change. The check keeps it in the range the plans allow.
    op.add_column(
        "allowance_usage",
        sa.Column("carried_in", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )
    op.create_check_constraint(
        "ck_allowance_usage_carried", "allowance_usage", "carried_in BETWEEN 0 AND 100"
    )


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
