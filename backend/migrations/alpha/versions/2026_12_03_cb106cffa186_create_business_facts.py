"""create business facts

Revision ID: cb106cffa186
Revises: d20e706d7292
Create Date: 2026-12-03 20:52:12.306183

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'cb106cffa186'
down_revision: str | Sequence[str] | None = 'd20e706d7292'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Facts about a business. Spotted ones wait as "pending" until the founder confirms them;
    # only "confirmed" facts reach the board. Nothing is removed: a changed value marks the old
    # one "replaced", and the owner of every row is its business (rule 9).
    op.create_table(
        "business_facts",
        sa.Column("fact_id", sa.String(32), primary_key=True),
        sa.Column(
            "business_id", sa.String(32), sa.ForeignKey("businesses.business_id"), nullable=False
        ),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("value", sa.String(80), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("source_chat_id", sa.String(32), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("decided_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('pending', 'confirmed', 'rejected', 'replaced')",
            name="ck_business_facts_status",
        ),
    )
    op.create_index("ix_business_facts_business", "business_facts", ["business_id", "status"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
