"""create call_requests; allow 'call' in allowance_usage

Revision ID: 4c7d2e9a1b36
Revises: 89bea774bb15
Create Date: 2026-12-24 12:00:00

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.

The one exception in this file was approved by the user on 2026-12-24 (docs/ANSWERS.md row 116):
the check constraint ck_allowance_usage_kind is dropped and added again with 'call' allowed.
Oracle can't change a check constraint in place. No row is changed or removed.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '4c7d2e9a1b36'
down_revision: str | Sequence[str] | None = '89bea774bb15'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Included consultant calls are counted with the other allowances (quotas feature).
    op.drop_constraint("ck_allowance_usage_kind", "allowance_usage", type_="check")
    op.create_check_constraint(
        "ck_allowance_usage_kind",
        "allowance_usage",
        "kind IN ('board_session', 'deep_research', 'quick_task', 'call')",
    )

    # A founder's request for an included consultant call (consultant feature, ANSWERS 113-115).
    # Disha reaches the founder through their sign-in email (read from Clerk), so no phone or
    # email is stored here. period_start is the allowance period the call was taken from, so a
    # cancelled request gives it back to that same period. note: at most 500 characters.
    op.create_table(
        "call_requests",
        sa.Column("request_id", sa.String(32), primary_key=True),
        sa.Column(
            "business_id", sa.String(32), sa.ForeignKey("businesses.business_id"), nullable=False
        ),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("closed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('requested', 'done', 'cancelled')", name="ck_call_requests_status"
        ),
    )
    op.create_index("ix_call_requests_business", "call_requests", ["business_id", "created_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
