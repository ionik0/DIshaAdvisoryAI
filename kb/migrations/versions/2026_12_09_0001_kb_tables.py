"""Create the five KB tables and grant them to the read and write roles.

Revision ID: 0001
Revises:
Create Date: 2026-12-09

Only add tables, columns and indexes here (CLAUDE.md Rule 0). Runs as KB_OWNER (or KB_TEST).
The roles KB_READ_ROLE and KB_WRITE_ROLE come from scripts/create_users.sql.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Status values: pending = in the review queue; approved = live; held = flagged, needs a
# check (K10); expired = past valid_until, back in review (K8); retired = replaced by a newer
# approved batch (kept for history, never returned).
_STATUS = "status VARCHAR2(10) DEFAULT 'pending' NOT NULL CHECK (status IN " \
    "('pending', 'approved', 'held', 'expired', 'retired'))"

_TABLES = [
    """CREATE TABLE kb_sources (
        source_id        VARCHAR2(64) PRIMARY KEY,
        name             VARCHAR2(200) NOT NULL,
        url              VARCHAR2(500) NOT NULL,
        licence          VARCHAR2(200) NOT NULL,
        terms_checked_on DATE NOT NULL,
        reviewer         VARCHAR2(100) NOT NULL,
        tag_type         VARCHAR2(40) NOT NULL,
        refresh          VARCHAR2(12) NOT NULL,
        last_refreshed   DATE
    )""",
    f"""CREATE TABLE kb_chunks (
        chunk_id      VARCHAR2(36) PRIMARY KEY,
        source_id     VARCHAR2(64) NOT NULL REFERENCES kb_sources (source_id),
        batch_id      VARCHAR2(36) NOT NULL,
        collection    VARCHAR2(20) NOT NULL,
        title         VARCHAR2(300) NOT NULL,
        text          CLOB NOT NULL,
        embedding     VECTOR(1024, FLOAT32) NOT NULL,
        industries    VARCHAR2(400),
        plans         VARCHAR2(100),
        agent_roles   VARCHAR2(100),
        country       VARCHAR2(6),
        city          VARCHAR2(40),
        business_id   VARCHAR2(36),
        published_on  DATE NOT NULL,
        valid_until   DATE,
        {_STATUS},
        created_at    TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
    )""",
    f"""CREATE TABLE kb_benchmarks (
        benchmark_id  VARCHAR2(120) NOT NULL,
        source_id     VARCHAR2(64) NOT NULL REFERENCES kb_sources (source_id),
        batch_id      VARCHAR2(36) NOT NULL,
        industry      VARCHAR2(30) NOT NULL,
        metric        VARCHAR2(60) NOT NULL,
        value         VARCHAR2(40) NOT NULL,
        unit          VARCHAR2(10) NOT NULL,
        year          NUMBER(4) NOT NULL,
        geography     VARCHAR2(6) NOT NULL,
        indicative    NUMBER(1) DEFAULT 0 NOT NULL CHECK (indicative IN (0, 1)),
        published_on  DATE NOT NULL,
        valid_until   DATE,
        {_STATUS},
        PRIMARY KEY (benchmark_id, batch_id)
    )""",
    """CREATE TABLE kb_ingest_log (
        log_id          NUMBER GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        batch_id        VARCHAR2(36) NOT NULL,
        action          VARCHAR2(20) NOT NULL,
        chunk_count     NUMBER NOT NULL,
        benchmark_count NUMBER NOT NULL,
        actor           VARCHAR2(100) NOT NULL,
        at              TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
    )""",
    """CREATE TABLE kb_feedback (
        feedback_id  VARCHAR2(36) PRIMARY KEY,
        chunk_id     VARCHAR2(36) NOT NULL,
        business_id  VARCHAR2(36) NOT NULL,
        verdict      VARCHAR2(10) NOT NULL CHECK (verdict IN ('helpful', 'wrong')),
        note         VARCHAR2(500),
        at           TIMESTAMP DEFAULT SYSTIMESTAMP NOT NULL
    )""",
]

_INDEXES = [
    "CREATE INDEX kb_chunks_status_ix ON kb_chunks (status, valid_until)",
    "CREATE INDEX kb_chunks_business_ix ON kb_chunks (business_id)",
    "CREATE INDEX kb_chunks_batch_ix ON kb_chunks (batch_id)",
    "CREATE INDEX kb_chunks_title_ix ON kb_chunks (source_id, title)",  # approve: retire old
    "CREATE INDEX kb_benchmarks_batch_ix ON kb_benchmarks (batch_id)",
    "CREATE INDEX kb_benchmarks_lookup_ix ON kb_benchmarks (industry, geography)",  # retrieval
    "CREATE INDEX kb_benchmarks_status_ix ON kb_benchmarks (status, valid_until)",
    "CREATE INDEX kb_feedback_business_ix ON kb_feedback (business_id)",
    # Keyword search (Oracle Text), kept in step with every commit.
    "CREATE INDEX kb_chunks_text_ix ON kb_chunks (text) INDEXTYPE IS CTXSYS.CONTEXT "
    "PARAMETERS ('SYNC (ON COMMIT)')",
    # No vector index until about 50,000 chunks: exact search is fast enough below that.
]

# Least privilege: reads for /retrieve and /ask; inserts and updates for ingestion.
# DELETE is granted later, with the documents feature and the DPDP job (K13).
_GRANTS = [
    "GRANT SELECT ON kb_sources TO KB_READ_ROLE",
    "GRANT SELECT ON kb_chunks TO KB_READ_ROLE",
    "GRANT SELECT ON kb_benchmarks TO KB_READ_ROLE",
    "GRANT SELECT, INSERT, UPDATE ON kb_sources TO KB_WRITE_ROLE",
    "GRANT SELECT, INSERT, UPDATE ON kb_chunks TO KB_WRITE_ROLE",
    "GRANT SELECT, INSERT, UPDATE ON kb_benchmarks TO KB_WRITE_ROLE",
    "GRANT INSERT ON kb_ingest_log TO KB_WRITE_ROLE",
    "GRANT INSERT ON kb_feedback TO KB_WRITE_ROLE",
]


def upgrade() -> None:
    for statement in _TABLES + _INDEXES + _GRANTS:
        op.execute(statement)


def downgrade() -> None:
    raise RuntimeError("Downgrades are turned off (CLAUDE.md Rule 0). Write a new migration.")
