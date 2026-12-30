"""SQL for the backup, one fixed set per table (rule 21: no table name ever comes from input).

Backup reads as the schema owner, whom the privacy lock lets see every row (migration 0002).
Rows are read in pages by primary key (keyset paging: `key > last key seen`), so each page is
one fast index range and no row is read twice. Restore writes only into KB_TEST's own tables.
Bind names start with v_ because some column names (at, value, year) can't be bind names.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import LiteralString


@dataclass(frozen=True)
class Table:
    name: str
    columns: tuple[str, ...]  # every column, in the order of the SELECT
    page: LiteralString  # next page after the last key seen
    keys: tuple[tuple[str, str], ...]  # (bind name, column) of the page key
    insert: LiteralString
    count: LiteralString
    times: frozenset[str] = frozenset()  # DATE and TIMESTAMP columns
    vectors: frozenset[str] = frozenset()  # VECTOR(1024, FLOAT32) columns
    not_inserted: frozenset[str] = frozenset()  # made by the database (identity)

    def start(self) -> dict[str, object]:
        return {bind: None for bind, _ in self.keys}

    def after(self, row: dict[str, object]) -> dict[str, object]:
        return {bind: row[column] for bind, column in self.keys}


SOURCES = Table(
    name="kb_sources",
    columns=("source_id", "name", "url", "licence", "terms_checked_on", "reviewer", "tag_type",
             "refresh", "last_refreshed"),
    page="""
SELECT source_id, name, url, licence, terms_checked_on, reviewer, tag_type, refresh,
       last_refreshed
FROM kb_sources WHERE :after IS NULL OR source_id > :after
ORDER BY source_id FETCH FIRST :limit ROWS ONLY""",
    keys=(("after", "source_id"),),
    insert="""
INSERT INTO kb_sources (source_id, name, url, licence, terms_checked_on, reviewer, tag_type,
                        refresh, last_refreshed)
VALUES (:v_source_id, :v_name, :v_url, :v_licence, :v_terms_checked_on, :v_reviewer,
        :v_tag_type, :v_refresh, :v_last_refreshed)""",
    count="SELECT COUNT(*) AS n FROM kb_sources",
    times=frozenset({"terms_checked_on", "last_refreshed"}),
)

CHUNKS = Table(
    name="kb_chunks",
    columns=("chunk_id", "source_id", "batch_id", "collection", "title", "text", "embedding",
             "industries", "plans", "agent_roles", "country", "city", "business_id",
             "published_on", "valid_until", "status", "created_at", "hidden_at", "content_key",
             "embed_model"),
    page="""
SELECT chunk_id, source_id, batch_id, collection, title, text, embedding, industries, plans,
       agent_roles, country, city, business_id, published_on, valid_until, status, created_at,
       hidden_at, content_key, embed_model
FROM kb_chunks WHERE :after IS NULL OR chunk_id > :after
ORDER BY chunk_id FETCH FIRST :limit ROWS ONLY""",
    keys=(("after", "chunk_id"),),
    insert="""
INSERT INTO kb_chunks (chunk_id, source_id, batch_id, collection, title, text, embedding,
                       industries, plans, agent_roles, country, city, business_id,
                       published_on, valid_until, status, created_at, hidden_at, content_key,
                       embed_model)
VALUES (:v_chunk_id, :v_source_id, :v_batch_id, :v_collection, :v_title, :v_text,
        :v_embedding, :v_industries, :v_plans, :v_agent_roles, :v_country, :v_city,
        :v_business_id, :v_published_on, :v_valid_until, :v_status, :v_created_at,
        :v_hidden_at, :v_content_key, :v_embed_model)""",
    count="SELECT COUNT(*) AS n FROM kb_chunks",
    times=frozenset({"published_on", "valid_until", "created_at", "hidden_at"}),
    vectors=frozenset({"embedding"}),
)

BENCHMARKS = Table(
    name="kb_benchmarks",
    columns=("benchmark_id", "source_id", "batch_id", "industry", "metric", "value", "unit",
             "year", "geography", "indicative", "published_on", "valid_until", "status"),
    page="""
SELECT benchmark_id, source_id, batch_id, industry, metric, value, unit, year, geography,
       indicative, published_on, valid_until, status
FROM kb_benchmarks
WHERE :after_id IS NULL OR benchmark_id > :after_id
   OR (benchmark_id = :after_id AND batch_id > :after_batch)
ORDER BY benchmark_id, batch_id FETCH FIRST :limit ROWS ONLY""",
    keys=(("after_id", "benchmark_id"), ("after_batch", "batch_id")),
    insert="""
INSERT INTO kb_benchmarks (benchmark_id, source_id, batch_id, industry, metric, value, unit,
                           year, geography, indicative, published_on, valid_until, status)
VALUES (:v_benchmark_id, :v_source_id, :v_batch_id, :v_industry, :v_metric, :v_value,
        :v_unit, :v_year, :v_geography, :v_indicative, :v_published_on, :v_valid_until,
        :v_status)""",
    count="SELECT COUNT(*) AS n FROM kb_benchmarks",
    times=frozenset({"published_on", "valid_until"}),
)

INGEST_LOG = Table(
    name="kb_ingest_log",
    columns=("log_id", "batch_id", "action", "chunk_count", "benchmark_count", "actor", "at",
             "content_key"),
    page="""
SELECT log_id, batch_id, action, chunk_count, benchmark_count, actor, at, content_key
FROM kb_ingest_log WHERE :after IS NULL OR log_id > :after
ORDER BY log_id FETCH FIRST :limit ROWS ONLY""",
    keys=(("after", "log_id"),),
    # log_id is GENERATED ALWAYS: the restored copy numbers its rows again, in the same order.
    insert="""
INSERT INTO kb_ingest_log (batch_id, action, chunk_count, benchmark_count, actor, at,
                           content_key)
VALUES (:v_batch_id, :v_action, :v_chunk_count, :v_benchmark_count, :v_actor, :v_at,
        :v_content_key)""",
    count="SELECT COUNT(*) AS n FROM kb_ingest_log",
    times=frozenset({"at"}),
    not_inserted=frozenset({"log_id"}),
)

FEEDBACK = Table(
    name="kb_feedback",
    columns=("feedback_id", "chunk_id", "business_id", "verdict", "note", "at"),
    page="""
SELECT feedback_id, chunk_id, business_id, verdict, note, at
FROM kb_feedback WHERE :after IS NULL OR feedback_id > :after
ORDER BY feedback_id FETCH FIRST :limit ROWS ONLY""",
    keys=(("after", "feedback_id"),),
    insert="""
INSERT INTO kb_feedback (feedback_id, chunk_id, business_id, verdict, note, at)
VALUES (:v_feedback_id, :v_chunk_id, :v_business_id, :v_verdict, :v_note, :v_at)""",
    count="SELECT COUNT(*) AS n FROM kb_feedback",
    times=frozenset({"at"}),
)

FEEDBACK_TOTALS = Table(
    name="kb_feedback_totals",
    columns=("chunk_id", "helpful", "wrong", "updated_at"),
    page="""
SELECT chunk_id, helpful, wrong, updated_at
FROM kb_feedback_totals WHERE :after IS NULL OR chunk_id > :after
ORDER BY chunk_id FETCH FIRST :limit ROWS ONLY""",
    keys=(("after", "chunk_id"),),
    insert="""
INSERT INTO kb_feedback_totals (chunk_id, helpful, wrong, updated_at)
VALUES (:v_chunk_id, :v_helpful, :v_wrong, :v_updated_at)""",
    count="SELECT COUNT(*) AS n FROM kb_feedback_totals",
    times=frozenset({"updated_at"}),
)

# Restore order: sources first, because chunks and benchmarks point to them.
TABLES: tuple[Table, ...] = (SOURCES, CHUNKS, BENCHMARKS, INGEST_LOG, FEEDBACK,
                             FEEDBACK_TOTALS)
BY_NAME: dict[str, Table] = {table.name: table for table in TABLES}

# The public copy (Cloudflare R2, outside India): shared pages, figures and sources only. Never a
# founder's upload, feedback or the log.
PUBLIC_CHUNKS = replace(CHUNKS, page="""
SELECT chunk_id, source_id, batch_id, collection, title, text, embedding, industries, plans,
       agent_roles, country, city, business_id, published_on, valid_until, status, created_at,
       hidden_at, content_key, embed_model
FROM kb_chunks
WHERE business_id IS NULL AND collection <> 'uploads' AND (:after IS NULL OR chunk_id > :after)
ORDER BY chunk_id FETCH FIRST :limit ROWS ONLY""")
PUBLIC_TABLES: tuple[Table, ...] = (SOURCES, PUBLIC_CHUNKS, BENCHMARKS)
