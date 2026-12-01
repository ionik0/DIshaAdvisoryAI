"""create businesses

Revision ID: 86050eccc085
Revises: 1a6895f91254
Create Date: 2026-12-01 15:19:13.260383

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '86050eccc085'
down_revision: str | Sequence[str] | None = '1a6895f91254'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One row per business. user_id is the owner; every query filters by it (rule 9).
    # stage_db is the logical stage database for this business's sessions (rule 15).
    # deleted_at is set instead of removing the row (Rule 0).
    op.create_table(
        "businesses",
        sa.Column("business_id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("industry", sa.String(30), nullable=False),
        sa.Column("business_size", sa.String(10), nullable=False),
        sa.Column("team_size", sa.Integer(), nullable=False),
        sa.Column("stage", sa.Integer(), nullable=False),
        sa.Column("stage_db", sa.String(10), nullable=False),
        sa.Column("capital_inr", sa.Numeric(16, 0), nullable=True),
        sa.Column("users_count", sa.Numeric(12, 0), nullable=True),
        sa.Column("paying_users", sa.Numeric(12, 0), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("updated_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint("stage BETWEEN 1 AND 4", name="ck_businesses_stage"),
        sa.CheckConstraint(
            "stage_db IN ('stage1', 'stage2', 'stage3', 'stage4')", name="ck_businesses_stage_db"
        ),
    )
    # Lists and counts are "this owner's businesses, newest first" (rule 36).
    op.create_index("ix_businesses_user_created", "businesses", ["user_id", "created_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
