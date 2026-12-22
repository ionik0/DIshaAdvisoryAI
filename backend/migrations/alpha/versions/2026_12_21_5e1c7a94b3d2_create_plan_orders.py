"""create plan orders

Revision ID: 5e1c7a94b3d2
Revises: 3b8d0f6e2a19
Create Date: 2026-12-21 18:00:00.000000

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '5e1c7a94b3d2'
down_revision: str | Sequence[str] | None = '3b8d0f6e2a19'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One row per attempt to buy a plan (billing feature). A paid row is also the founder's plan,
    # from paid_at to plan_ends_at. Times are plain UTC.
    # user_id is empty only after the account was removed (DPDP): the payment record stays for
    # the accounts, without the person.
    op.create_table(
        "plan_orders",
        sa.Column("order_id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=True),
        sa.Column("plan", sa.String(20), nullable=False),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("college_code", sa.String(20), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("link_id", sa.String(40), nullable=True),
        sa.Column("link_url", sa.String(500), nullable=True),
        sa.Column("link_expires_at", sa.TIMESTAMP, nullable=True),
        sa.Column("payment_id", sa.String(40), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP, nullable=False),
        sa.Column("paid_at", sa.TIMESTAMP, nullable=True),
        sa.Column("plan_ends_at", sa.TIMESTAMP, nullable=True),
        # One payment can start only one plan.
        sa.UniqueConstraint("payment_id", name="uq_plan_orders_payment"),
        sa.CheckConstraint("status IN ('created', 'paid')", name="ck_plan_orders_status"),
        sa.CheckConstraint("amount_paise > 0", name="ck_plan_orders_amount"),
        # A paid order always says which payment, when, and until when the plan runs.
        sa.CheckConstraint(
            "status = 'created' OR (payment_id IS NOT NULL AND paid_at IS NOT NULL "
            "AND plan_ends_at IS NOT NULL)",
            name="ck_plan_orders_paid",
        ),
    )
    # The founder's current plan and open order: read on every session.
    op.create_index("ix_plan_orders_user", "plan_orders", ["user_id", "status", "plan_ends_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
