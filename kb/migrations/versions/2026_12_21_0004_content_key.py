"""Content versions matched by file, not title.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21

Additive only (CLAUDE.md Rule 0): two new nullable columns and one index; nothing is dropped.
Runs as KB_OWNER (or KB_TEST).

Each Disha passage now remembers the content file it came from (content_key, e.g.
"about/02-consulting-model"). Approving a new version retires the old one by that key, so a
changed title no longer leaves two versions live, and `kb_content.py retire KEY` can take one
page offline (ANSWERS 114). Founder uploads keep content_key empty. The older (source_id, title)
index from 0001 is no longer used by approve; it stays, because removing it would be a
destructive change.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATEMENTS = [
    "ALTER TABLE kb_chunks ADD (content_key VARCHAR2(120))",
    "CREATE INDEX kb_chunks_key_ix ON kb_chunks (content_key, status)",
    # Which page a retire changed (the batch_id column holds 36 characters, too short for it).
    "ALTER TABLE kb_ingest_log ADD (content_key VARCHAR2(120))",
]


def upgrade() -> None:
    for statement in _STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
