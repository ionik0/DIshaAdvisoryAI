"""create consent records

Revision ID: 1a6895f91254
Revises: 41ec97a589bb
Create Date: 2026-12-01 15:04:46.546564

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '1a6895f91254'
down_revision: str | Sequence[str] | None = '41ec97a589bb'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One row per choice a founder makes; rows are only ever added, so together they record
    # what was agreed and when (DPDP). The latest row per user is their current choice.
    op.create_table(
        "consent_records",
        sa.Column("record_id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("version", sa.String(20), nullable=False),
        sa.Column("anonymised_use", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("SYSTIMESTAMP"),
            nullable=False,
        ),
    )
    # Every lookup is "this user's latest choice" (rule 36: an index for every WHERE).
    op.create_index("ix_consent_user_created", "consent_records", ["user_id", "created_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
