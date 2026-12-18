"""create model usage and daily spend

Revision ID: 7c3e91a2d5f4
Revises: cb106cffa186
Create Date: 2026-12-18 12:00:00.000000

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '7c3e91a2d5f4'
down_revision: str | Sequence[str] | None = 'cb106cffa186'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Tokens and cost of each session, one row per model (CLAUDE.md rule 20). The owner of every
    # row is its business (rule 9); the DPDP deletion job must include this table.
    # cost_usd is NULL only if a model had no price (it should never happen).
    op.create_table(
        "model_usage",
        sa.Column("usage_id", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(64), sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column(
            "business_id", sa.String(32), sa.ForeignKey("businesses.business_id"), nullable=False
        ),
        sa.Column("chat_id", sa.String(32), sa.ForeignKey("chats.chat_id"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("calls", sa.Integer, nullable=False),
        sa.Column("input_tokens", sa.Integer, nullable=False),
        sa.Column("output_tokens", sa.Integer, nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.CheckConstraint(
            "kind IN ('board_session', 'deep_research', 'quick_task')",
            name="ck_model_usage_kind",
        ),
        sa.CheckConstraint(
            "calls >= 0 AND input_tokens >= 0 AND output_tokens >= 0",
            name="ck_model_usage_counts",
        ),
    )
    # A business's usage over time (cost reports, DPDP deletion).
    op.create_index("ix_model_usage_business", "model_usage", ["business_id", "created_at"])

    # Money spent on paid models per day (India time), across all founders, for the daily limit.
    # No client data: one row per day.
    op.create_table(
        "daily_spend",
        sa.Column("spend_day", sa.Date, primary_key=True),
        sa.Column("cost_usd", sa.Numeric(14, 6), nullable=False),
        sa.CheckConstraint("cost_usd >= 0", name="ck_daily_spend_cost"),
    )


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
