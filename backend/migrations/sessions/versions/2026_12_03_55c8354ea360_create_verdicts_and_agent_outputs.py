"""create verdicts and agent outputs

Revision ID: 55c8354ea360
Revises: e5006566624a
Create Date: 2026-12-03 18:36:17.386680

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '55c8354ea360'
down_revision: str | Sequence[str] | None = 'e5006566624a'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # One verdict per answered question; the board's message holds the text the founder saw.
    op.create_table(
        "verdicts",
        sa.Column("verdict_id", sa.String(32), primary_key=True),
        sa.Column("chat_id", sa.String(32), nullable=False),
        sa.Column("business_id", sa.String(32), nullable=False),
        sa.Column("message_id", sa.String(32), nullable=False),
        sa.Column("verdict", sa.String(30), nullable=False),
        sa.Column("body_json", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("SYSTIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "verdict IN ('viable', 'viable_with_conditions', 'not_viable')",
            name="ck_verdicts_verdict",
        ),
    )
    op.create_index("ix_verdicts_chat", "verdicts", ["chat_id", "created_at"])
    op.create_index("ix_verdicts_business", "verdicts", ["business_id"])

    # Each agent's work behind a verdict: stored only, never sent whole (docs/BOARD.md).
    op.create_table(
        "agent_outputs",
        sa.Column("output_id", sa.String(32), primary_key=True),
        sa.Column(
            "verdict_id", sa.String(32), sa.ForeignKey("verdicts.verdict_id"), nullable=False
        ),
        sa.Column("business_id", sa.String(32), nullable=False),
        sa.Column("agent", sa.String(20), nullable=False),
        sa.Column("model", sa.String(80), nullable=False),
        sa.Column("output_json", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("SYSTIMESTAMP"),
            nullable=False,
        ),
    )
    op.create_index("ix_agent_outputs_verdict", "agent_outputs", ["verdict_id"])
    op.create_index("ix_agent_outputs_business", "agent_outputs", ["business_id"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
