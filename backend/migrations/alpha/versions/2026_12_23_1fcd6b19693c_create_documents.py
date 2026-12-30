"""create documents

Revision ID: 1fcd6b19693c
Revises: 9a4d2c6f81e7
Create Date: 2026-12-23 12:00:00

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Removing or renaming anything needs
its own PR, a backup first, and the user's explicit yes.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '1fcd6b19693c'
down_revision: str | Sequence[str] | None = '9a4d2c6f81e7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A founder's uploaded files (uploads feature). The file itself is not kept here: the KB
    # stores its passages, private to the business. This row tracks the reading (status) and
    # holds what the founder must fix when lines look like instructions to the AI (flagged_json,
    # at most 4,000 characters). document_id is a UUID4 with dashes, as the KB needs.
    op.create_table(
        "documents",
        sa.Column("document_id", sa.String(36), primary_key=True),
        sa.Column(
            "business_id", sa.String(32), sa.ForeignKey("businesses.business_id"), nullable=False
        ),
        sa.Column("file_name", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(4), nullable=False),
        sa.Column("size_bytes", sa.Integer, nullable=False),
        sa.Column("status", sa.String(14), nullable=False),
        sa.Column("passages", sa.Integer, nullable=True),
        sa.Column("flagged_json", sa.String(4000), nullable=True),
        sa.Column("created_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("finished_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('reading', 'loaded', 'needs_changes', 'failed')",
            name="ck_documents_status",
        ),
        sa.CheckConstraint(
            "kind IN ('pdf', 'docx', 'txt', 'csv', 'jpg', 'png')", name="ck_documents_kind"
        ),
    )
    op.create_index("ix_documents_business", "documents", ["business_id", "created_at"])


def downgrade() -> None:
    # Going back can lose data, so downgrades are turned off (CLAUDE.md Rule 0).
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
