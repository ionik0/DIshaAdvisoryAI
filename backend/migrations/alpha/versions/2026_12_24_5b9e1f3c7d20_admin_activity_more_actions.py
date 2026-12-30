"""allow more actions in admin_activity

Revision ID: 5b9e1f3c7d20
Revises: 7e2b5d8c3a41
Create Date: 2026-12-24 18:00:00

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.

The one exception in this file was approved by the user on 2026-12-24 (docs/ANSWERS.md row 128):
the check constraint ck_admin_activity_action is dropped and added again with more actions
allowed. Oracle can't change a check constraint in place. No row is changed or removed.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = '5b9e1f3c7d20'
down_revision: str | Sequence[str] | None = '7e2b5d8c3a41'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # checked_payment: admin slice 2 (Check with Razorpay). The other four are for slices 3
    # (call requests) and 4 (deletions with Restore), added now so the constraint changes once.
    op.drop_constraint("ck_admin_activity_action", "admin_activity", type_="check")
    op.create_check_constraint(
        "ck_admin_activity_action",
        "admin_activity",
        "action IN ('listed_founders', 'searched_founders', 'viewed_founder', 'checked_payment', "
        "'marked_call_done', 'cancelled_call', 'restored_business', 'restored_account')",
    )


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
