"""create subscriptions and payment plans, add tokens to plan orders

Revision ID: 9a4d2c6f81e7
Revises: 5e1c7a94b3d2
Create Date: 2026-12-21 20:00:00.000000

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '9a4d2c6f81e7'
down_revision: str | Sequence[str] | None = '5e1c7a94b3d2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One row per autopay permission (Pro monthly). Times are plain UTC, like plan_orders.
    # user_id is empty only after the account was removed (DPDP).
    op.create_table(
        "subscriptions",
        sa.Column("subscription_id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=True),
        sa.Column("plan", sa.String(20), nullable=False),
        sa.Column("amount_paise", sa.Integer, nullable=False),
        sa.Column("college_code", sa.String(20), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("provider_id", sa.String(40), nullable=True),
        sa.Column("link_url", sa.String(500), nullable=True),
        sa.Column("link_expires_at", sa.TIMESTAMP, nullable=True),
        sa.Column("created_at", sa.TIMESTAMP, nullable=False),
        sa.UniqueConstraint("provider_id", name="uq_subscriptions_provider"),
        sa.CheckConstraint(
            "status IN ('created', 'active', 'ended')", name="ck_subscriptions_status"
        ),
        sa.CheckConstraint("amount_paise > 0", name="ck_subscriptions_amount"),
    )
    op.create_index("ix_subscriptions_user", "subscriptions", ["user_id", "status"])

    # The monthly prices the payment provider already knows, with its ID for each.
    op.create_table(
        "payment_plans",
        sa.Column("plan", sa.String(20), primary_key=True),
        sa.Column("amount_paise", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("provider_plan_id", sa.String(40), nullable=False),
        sa.Column("created_at", sa.TIMESTAMP, nullable=False),
    )

    # An order can now also be for tokens (then `plan` is the board they run and `plan_ends_at`
    # is when they expire), or one month of a subscription.
    op.add_column(
        "plan_orders", sa.Column("tokens", sa.Integer, nullable=False, server_default="0")
    )
    op.add_column(
        "plan_orders", sa.Column("tokens_used", sa.Integer, nullable=False, server_default="0")
    )
    op.add_column("plan_orders", sa.Column("subscription_id", sa.String(32), nullable=True))
    op.create_check_constraint(
        "ck_plan_orders_tokens", "plan_orders", "tokens_used >= 0 AND tokens_used <= tokens"
    )
    op.create_foreign_key(
        "fk_plan_orders_subscription", "plan_orders", "subscriptions",
        ["subscription_id"], ["subscription_id"],
    )
    op.create_index("ix_plan_orders_subscription", "plan_orders", ["subscription_id"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
