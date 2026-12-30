"""users.last_seen_on; admin_activity

Revision ID: 7e2b5d8c3a41
Revises: 4c7d2e9a1b36
Create Date: 2026-12-24 18:00:00

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7e2b5d8c3a41'
down_revision: str | Sequence[str] | None = '4c7d2e9a1b36'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # The last India-time day the founder opened the app (ANSWERS 123), written at most once a
    # day. The admin overview counts today's active founders from it. NULL: not seen since this
    # column was added.
    op.add_column("users", sa.Column("last_seen_on", sa.Date(), nullable=True))
    op.create_index("ix_users_last_seen", "users", ["last_seen_on"])

    # Which admin did what, and when (admin dashboard). subject_user_id is the founder the action
    # was about, if any; the DPDP deletion job sets it to NULL when that founder's account is
    # deleted, so the record stays but no longer points to the person. No search text or other
    # personal data is stored here.
    op.create_table(
        "admin_activity",
        sa.Column("activity_id", sa.String(32), primary_key=True),
        sa.Column("admin_user_id", sa.String(64), nullable=False),
        sa.Column("action", sa.String(30), nullable=False),
        sa.Column("subject_user_id", sa.String(64), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint(
            "action IN ('listed_founders', 'searched_founders', 'viewed_founder')",
            name="ck_admin_activity_action",
        ),
    )
    op.create_index("ix_admin_activity_created", "admin_activity", ["created_at"])
    op.create_index("ix_admin_activity_subject", "admin_activity", ["subject_user_id"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
