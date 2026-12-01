"""create chats

Revision ID: c487ebb059bc
Revises: 86050eccc085
Create Date: 2026-12-01 17:27:09.371992

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c487ebb059bc'
down_revision: str | Sequence[str] | None = '86050eccc085'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The index of every session (chat). Its messages live in the stage DB named in stage_db,
    # which never changes, even if the business later moves to another stage (rule 15).
    op.create_table(
        "chats",
        sa.Column("chat_id", sa.String(32), primary_key=True),
        sa.Column(
            "business_id", sa.String(32), sa.ForeignKey("businesses.business_id"), nullable=False
        ),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("stage_db", sa.String(10), nullable=False),
        sa.Column("title", sa.String(80), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("last_active_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "stage_db IN ('stage1', 'stage2', 'stage3', 'stage4')", name="ck_chats_stage_db"
        ),
    )
    # A business's sessions, most recently active first (rule 36).
    op.create_index("ix_chats_business_active", "chats", ["business_id", "last_active_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
