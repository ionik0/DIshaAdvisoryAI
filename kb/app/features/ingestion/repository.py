"""SQL for ingestion. Fixed statements with bind variables only (rule 21). Run as KB_WRITE."""

from __future__ import annotations

from array import array
from datetime import date

from app.core.ports import Params, ReadDatabase, Row, Step
from app.features.ingestion.models import Benchmark, Item, Source

UPSERT_SOURCE = """
MERGE INTO kb_sources s
USING (SELECT :source_id source_id FROM dual) n ON (s.source_id = n.source_id)
WHEN MATCHED THEN UPDATE SET name = :name, url = :url, licence = :licence,
    terms_checked_on = :terms_checked_on, reviewer = :reviewer, tag_type = :tag_type,
    refresh = :refresh
WHEN NOT MATCHED THEN INSERT (source_id, name, url, licence, terms_checked_on, reviewer,
    tag_type, refresh)
VALUES (:source_id, :name, :url, :licence, :terms_checked_on, :reviewer, :tag_type, :refresh)
"""

INSERT_CHUNK = """
INSERT INTO kb_chunks (chunk_id, source_id, batch_id, collection, title, text, embedding,
    industries, plans, agent_roles, country, city, published_on, valid_until, content_key,
    embed_model)
VALUES (:chunk_id, :source_id, :batch_id, :collection, :title, :text, :embedding,
    :industries, :plans, :agent_roles, :country, :city, :published_on, :valid_until,
    :content_key, :embed_model)
"""

INSERT_BENCHMARK = """
INSERT INTO kb_benchmarks (benchmark_id, source_id, batch_id, industry, metric, value, unit,
    year, geography, indicative, published_on, valid_until)
VALUES (:benchmark_id, :source_id, :batch_id, :industry, :metric, :value, :unit,
    :year, :geography, :indicative, :published_on, :valid_until)
"""

INSERT_LOG = """
INSERT INTO kb_ingest_log (batch_id, action, chunk_count, benchmark_count, actor)
VALUES (:batch_id, :action, :chunk_count, :benchmark_count, :actor)
"""

# Approving a batch: older live or expired versions of the same content files are retired (by
# file, so a changed title still replaces its old version), as are the live figures of the same
# source, metric, industry and place, whatever their year. The batch goes live, and its
# sources are marked refreshed. All in one transaction.
RETIRE_OLD_CHUNKS = """
UPDATE kb_chunks SET status = 'retired'
WHERE status IN ('approved', 'expired') AND business_id IS NULL AND content_key IN
    (SELECT content_key FROM kb_chunks WHERE batch_id = :batch_id AND content_key IS NOT NULL)
"""
APPROVE_CHUNKS = """
UPDATE kb_chunks SET status = 'approved' WHERE batch_id = :batch_id AND status = 'pending'
"""
RETIRE_OLD_BENCHMARKS = """
UPDATE kb_benchmarks SET status = 'retired'
WHERE status = 'approved' AND (source_id, industry, metric, geography) IN
    (SELECT source_id, industry, metric, geography FROM kb_benchmarks
     WHERE batch_id = :batch_id AND status = 'pending')
"""
APPROVE_BENCHMARKS = """
UPDATE kb_benchmarks SET status = 'approved' WHERE batch_id = :batch_id AND status = 'pending'
"""
MARK_REFRESHED = """
UPDATE kb_sources SET last_refreshed = :today WHERE source_id IN
    (SELECT source_id FROM kb_chunks WHERE batch_id = :batch_id
     UNION SELECT source_id FROM kb_benchmarks WHERE batch_id = :batch_id)
"""

# Holding a batch (the reviewer refuses it): its pending rows never go live. Fix the content
# and load it again as a new batch.
HOLD_CHUNKS = """
UPDATE kb_chunks SET status = 'held' WHERE batch_id = :batch_id AND status = 'pending'
"""
HOLD_BENCHMARKS = """
UPDATE kb_benchmarks SET status = 'held' WHERE batch_id = :batch_id AND status = 'pending'
"""

# Expiry (K8): live content past its valid_until goes back to review.
EXPIRE_CHUNKS = """
UPDATE kb_chunks SET status = 'expired' WHERE status = 'approved' AND valid_until < :today
"""
EXPIRE_BENCHMARKS = """
UPDATE kb_benchmarks SET status = 'expired' WHERE status = 'approved' AND valid_until < :today
"""

# Taking one Disha page offline (kb_content.py retire): marked retired, never deleted.
RETIRE_ITEM = """
UPDATE kb_chunks SET status = 'retired'
WHERE content_key = :content_key AND business_id IS NULL
  AND status IN ('approved', 'pending', 'held', 'expired')
"""
INSERT_RETIRE_LOG = """
INSERT INTO kb_ingest_log (batch_id, action, chunk_count, benchmark_count, actor, content_key)
VALUES (:batch_id, :action, :chunk_count, :benchmark_count, :actor, :content_key)
"""

# Taking one live figure offline (kb_content.py retire-figure): marked retired, never deleted.
RETIRE_FIGURE = """
UPDATE kb_benchmarks SET status = 'retired'
WHERE benchmark_id = :benchmark_id AND status = 'approved'
"""

# Disha pages the database still holds (not retired), for the daily check against content/.
CONTENT_KEYS = """
SELECT DISTINCT content_key FROM kb_chunks
WHERE business_id IS NULL AND content_key IS NOT NULL
  AND status IN ('approved', 'pending', 'held', 'expired')
FETCH FIRST :limit ROWS ONLY
"""

# Figures not yet expired, by source and batch: tells the daily job which sources need new ones.
FIGURE_BATCHES = """
SELECT source_id, batch_id, status, MAX(valid_until) AS valid_until FROM kb_benchmarks
WHERE status IN ('approved', 'pending', 'held') AND valid_until >= :today
GROUP BY source_id, batch_id, status
ORDER BY source_id, batch_id, status FETCH FIRST :limit ROWS ONLY
"""

# One source's last accepted figures, live ones first: what a new one is compared with. Expired
# ones count too, so a change whose old figure expires during its 7 days can still go live. One
# taken offline (retired) never counts.
LAST_FIGURES = """
SELECT industry, metric, geography, value, unit, year, status FROM kb_benchmarks
WHERE source_id = :source_id AND status IN ('approved', 'expired')
ORDER BY status, year DESC, valid_until DESC FETCH FIRST :limit ROWS ONLY
"""

# One source's figures that are waiting or were refused: the daily job compares them with the
# source every night (ANSWERS 130).
OPEN_FIGURES = """
SELECT benchmark_id, batch_id, status, industry, metric, geography, value, unit, year, valid_until
FROM kb_benchmarks
WHERE source_id = :source_id AND status IN ('pending', 'held') AND valid_until >= :today
ORDER BY batch_id, benchmark_id FETCH FIRST :limit ROWS ONLY
"""

# The source changed its value: the old waiting or refused one can no longer go live.
REPLACE_FIGURE = """
UPDATE kb_benchmarks SET status = 'retired'
WHERE benchmark_id = :benchmark_id AND batch_id = :batch_id AND status IN ('pending', 'held')
"""

# Refusing one figure of a batch; the others stay in review.
HOLD_FIGURE = """
UPDATE kb_benchmarks SET status = 'held'
WHERE benchmark_id = :benchmark_id AND batch_id = :batch_id AND status = 'pending'
"""

REVIEW_QUEUE = """
SELECT batch_id, status, COUNT(*) AS chunk_count, MIN(created_at) AS first_added
FROM kb_chunks WHERE status IN ('pending', 'held', 'expired') AND business_id IS NULL
GROUP BY batch_id, status ORDER BY first_added
FETCH FIRST :limit ROWS ONLY
"""


def _tags(values: list) -> str | None:
    """A tag list as ",a,b," so one value can be matched exactly; None means every value."""
    return "," + ",".join(values) + "," if values else None


def source_row(source: Source) -> Params:
    return {
        "source_id": source.id, "name": source.name, "url": source.url,
        "licence": source.licence, "terms_checked_on": source.terms_checked_on,
        "reviewer": source.reviewer, "tag_type": source.tag_type.value,
        "refresh": source.refresh.value,
    }


def chunk_row(chunk_id: str, batch_id: str, item: Item, text: str, vector: list[float],
              embed_model: str) -> Params:
    return {
        "chunk_id": chunk_id, "source_id": item.source, "batch_id": batch_id,
        "collection": item.collection.value, "title": item.title, "text": text,
        "embedding": array("f", vector),
        "industries": _tags(item.industries), "plans": _tags(item.plans),
        "agent_roles": _tags(item.agent_roles), "country": item.country, "city": item.city,
        "published_on": item.published_on, "valid_until": item.valid_until,
        "content_key": item.key, "embed_model": embed_model,
    }


def benchmark_row(batch_id: str, benchmark: Benchmark) -> Params:
    return {
        "benchmark_id": benchmark.benchmark_id, "source_id": benchmark.source,
        "batch_id": batch_id, "industry": str(benchmark.industry), "metric": benchmark.metric,
        "value": str(benchmark.value), "unit": benchmark.unit, "year": benchmark.year,
        "geography": benchmark.geography, "indicative": int(benchmark.indicative),
        "published_on": benchmark.published_on, "valid_until": benchmark.valid_until,
    }


def approve_steps(batch_id: str, today: date) -> list[Step]:
    one = [{"batch_id": batch_id}]
    return [
        (RETIRE_OLD_CHUNKS, one),
        (APPROVE_CHUNKS, one),
        (RETIRE_OLD_BENCHMARKS, one),
        (APPROVE_BENCHMARKS, one),
        (MARK_REFRESHED, [{"batch_id": batch_id, "today": today}]),
    ]


def hold_steps(batch_id: str) -> list[Step]:
    one = [{"batch_id": batch_id}]
    return [(HOLD_CHUNKS, one), (HOLD_BENCHMARKS, one)]


def expire_steps(today: date) -> list[Step]:
    one = [{"today": today}]
    return [(EXPIRE_CHUNKS, one), (EXPIRE_BENCHMARKS, one)]


async def review_queue(reader: ReadDatabase, limit: int = 100) -> list[Row]:
    return await reader.fetch_all(REVIEW_QUEUE, {}, limit)
