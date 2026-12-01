"""${message}

Track: stage (runs on stage1, stage2, stage3 and stage4: one schema, rule 14)
Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

Rules (CLAUDE.md Rule 0): additive only (create tables, add columns, add indexes). A migration that
drops or renames a table or column needs its own PR, a backup first, and explicit approval.
Downgrades are never run without explicit approval.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}

revision: str = ${repr(up_revision)}
down_revision: str | Sequence[str] | None = ${repr(down_revision)}
branch_labels: str | Sequence[str] | None = ${repr(branch_labels)}
depends_on: str | Sequence[str] | None = ${repr(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
