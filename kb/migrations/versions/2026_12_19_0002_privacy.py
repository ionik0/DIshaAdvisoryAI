"""Privacy: the hidden_at column, DELETE for the DPDP job, and the VPD privacy lock.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19

Additive only (CLAUDE.md Rule 0): one new nullable column, two grants, one function and two
policies. Runs as KB_OWNER (or KB_TEST), which needs CREATE PROCEDURE and EXECUTE on DBMS_RLS
(scripts/create_users.sql).

The privacy lock (Oracle Virtual Private Database): every SELECT, INSERT, UPDATE and DELETE on
kb_chunks and kb_feedback by KB_READ or KB_WRITE only sees or changes shared rows (no
business_id) and the rows of the business the connection was told about (the client identifier,
set by app/adapters/oracle/database.py on every borrow). A business can't be moved to another by
an UPDATE or written for another by an INSERT (update_check). The schema owner itself is not
limited, so migrations and restores see every row. This is a second layer: queries still filter
by business_id in SQL (K3).
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_STATEMENTS = [
    # Set when a founder deletes a business but keeps its data; retrieval skips hidden rows.
    "ALTER TABLE kb_chunks ADD (hidden_at TIMESTAMP)",
    # Hard deletes come only from the privacy endpoints the backend's DPDP job calls (K13).
    # SELECT on kb_feedback is needed because a DELETE with a WHERE reads the column.
    "GRANT DELETE ON kb_chunks TO KB_WRITE_ROLE",
    "GRANT SELECT, DELETE ON kb_feedback TO KB_WRITE_ROLE",
    # The predicate is fixed text; SYS_CONTEXT is read on every run of every statement, so a
    # STATIC policy (computed once, cheapest) is correct and the business_id index still works.
    """CREATE FUNCTION kb_business_rows (p_schema IN VARCHAR2, p_object IN VARCHAR2)
    RETURN VARCHAR2 AS
BEGIN
    RETURN 'business_id IS NULL'
        || ' OR business_id = SYS_CONTEXT(''USERENV'', ''CLIENT_IDENTIFIER'')'
        || ' OR SYS_CONTEXT(''USERENV'', ''SESSION_USER'') = '
        || DBMS_ASSERT.ENQUOTE_LITERAL(p_schema);
END;""",
]


def _policy(table: str) -> str:
    return f"""BEGIN
    DBMS_RLS.ADD_POLICY(
        object_schema   => SYS_CONTEXT('USERENV', 'CURRENT_SCHEMA'),
        object_name     => '{table}',
        policy_name     => '{table}_BY_BUSINESS',
        function_schema => SYS_CONTEXT('USERENV', 'CURRENT_SCHEMA'),
        policy_function => 'KB_BUSINESS_ROWS',
        statement_types => 'SELECT, INSERT, UPDATE, DELETE',
        update_check    => TRUE,
        policy_type     => DBMS_RLS.STATIC);
END;"""


def upgrade() -> None:
    for statement in [*_STATEMENTS, _policy("KB_CHUNKS"), _policy("KB_FEEDBACK")]:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
