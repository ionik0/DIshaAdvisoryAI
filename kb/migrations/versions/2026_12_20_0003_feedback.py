"""Feedback: one answer per business per passage, and the totals the maintenance pages show.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-20

Additive only (CLAUDE.md Rule 0): one unique index, one new table and grants; nothing is
dropped or renamed. Runs as KB_OWNER (or KB_TEST).

The privacy lock (0002) lets a connection see only its own business's feedback, so no query can
add up feedback across businesses. kb_feedback_totals holds, per shared Disha passage, only two
counts: no business ID, no note, no client data, so it needs no privacy lock. It is changed in
the same transaction as the founder's own feedback row (K12). Feedback on a founder's own
uploaded file is never counted here.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATEMENTS = [
    # A second click on the same passage replaces the first answer instead of adding one.
    "CREATE UNIQUE INDEX kb_feedback_one_ix ON kb_feedback (business_id, chunk_id)",
    """CREATE TABLE kb_feedback_totals (
        chunk_id    VARCHAR2(36) PRIMARY KEY,
        helpful     NUMBER(10) DEFAULT 0 NOT NULL CHECK (helpful >= 0),
        wrong       NUMBER(10) DEFAULT 0 NOT NULL CHECK (wrong >= 0),
        updated_at  TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
    )""",
    # UPDATE: a changed answer (MERGE). No new DELETE grant (K13).
    "GRANT UPDATE ON kb_feedback TO KB_WRITE_ROLE",
    "GRANT SELECT, INSERT, UPDATE ON kb_feedback_totals TO KB_WRITE_ROLE",
    "GRANT SELECT ON kb_feedback_totals TO KB_READ_ROLE",
]


def upgrade() -> None:
    for statement in _STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
