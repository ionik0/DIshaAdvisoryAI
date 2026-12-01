"""create messages

Revision ID: e5006566624a
Revises: 
Create Date: 2026-12-01 17:23:31.691560

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'e5006566624a'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The messages of every session in this stage. No foreign keys: chats live in Alpha, a
    # different database (rule 13), so the API checks the chat first. Every row carries
    # business_id, and every query filters by it (rule 9).
    op.create_table(
        "messages",
        sa.Column("message_id", sa.String(32), primary_key=True),
        sa.Column("chat_id", sa.String(32), nullable=False),
        sa.Column("business_id", sa.String(32), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(10), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("SYSTIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint("role IN ('founder', 'board')", name="ck_messages_role"),
        # One number per message in a chat; also the index for reading a chat in order.
        sa.UniqueConstraint("chat_id", "seq", name="uq_messages_chat_seq"),
    )
    # For finding all of one business's rows (DPDP deletion, rule 9).
    op.create_index("ix_messages_business", "messages", ["business_id"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
