"""Which embedding model made each passage's vector.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-26

Additive only (CLAUDE.md Rule 0): one new column; nothing is dropped. Runs as KB_OWNER (or KB_TEST).

Vectors from two models can't be compared: the search would still answer, only worse, and nobody
would notice. Meaning search therefore uses only vectors made by the model that is loaded
(retrieval/repository.py). NOT NULL without a default: a vector of unknown origin is refused. The
column is added while the table is still empty; on a table with rows Oracle refuses it and changes
nothing.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE kb_chunks ADD (embed_model VARCHAR2(60) NOT NULL)")


def downgrade() -> None:
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
