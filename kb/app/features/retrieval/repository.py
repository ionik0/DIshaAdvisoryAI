"""SQL for retrieval. Read-only (KB_READ); values always travel as bind variables (Rule 21).

Every query returns only live rows: approved and not past valid_until (K8). Private chunks
(business_id set) come back only for the business that owns them, and not while hidden (a
founder deleted the business but kept the data); public chunks have none. The same business is
passed to the database, whose privacy lock (VPD) enforces this a second time.
"""

from __future__ import annotations

import array
import datetime as dt
import re
from collections.abc import Sequence

from app.core.ports import ReadDatabase, Row

CANDIDATES = 20
"""Default rows each search returns; the reranker scores at most this many (RERANK_CANDIDATES)."""

_CHUNK_COLUMNS = """
    c.chunk_id, c.collection, c.title, c.text, c.industries, c.plans, c.agent_roles,
    c.country, c.city, c.business_id, c.published_on, s.name AS source_name,
    s.url AS source_url, s.tag_type
FROM kb_chunks c JOIN kb_sources s ON s.source_id = c.source_id
WHERE c.status = 'approved'
  AND (c.valid_until IS NULL OR c.valid_until >= :today)
  AND (c.business_id IS NULL OR c.business_id = :business_id)
  AND c.hidden_at IS NULL"""

MEANING_SEARCH = (
    "SELECT" + _CHUNK_COLUMNS + """
  AND c.embed_model = :embed_model
ORDER BY VECTOR_DISTANCE(c.embedding, :query_vector, COSINE)
FETCH FIRST :limit ROWS ONLY"""
)

KEYWORD_SEARCH = (
    "SELECT" + _CHUNK_COLUMNS + """
  AND CONTAINS(c.text, :terms, 1) > 0
ORDER BY SCORE(1) DESC
FETCH FIRST :limit ROWS ONLY"""
)

BENCHMARKS = """
SELECT b.benchmark_id, b.industry, b.metric, b.value, b.unit, b.year, b.geography,
       b.indicative, b.published_on, s.name AS source_name, s.tag_type
FROM kb_benchmarks b JOIN kb_sources s ON s.source_id = b.source_id
WHERE b.status = 'approved'
  AND (b.valid_until IS NULL OR b.valid_until >= :today)
  AND b.industry IN (:industry, 'all')
  AND b.geography IN (:country, 'GLOBAL')
ORDER BY b.year DESC
FETCH FIRST :limit ROWS ONLY"""

_WORD = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "should", "the", "to", "what", "when",
    "where", "which", "who", "why", "will", "with", "you", "your",
})
MAX_TERMS = 12


def keyword_terms(query: str) -> str:
    """Oracle Text query from the question's plain words only.

    The bind variable stops SQL injection, but CONTAINS has its own query language: letters
    and digits only, each word in {braces} (taken literally), joined with ACCUM so passages
    holding more of the words score higher. Empty when no word is left.
    """
    words: list[str] = []
    for word in _WORD.findall(query.lower()):
        if len(word) > 1 and word not in _STOPWORDS and word not in words:
            words.append(word)
    return " ACCUM ".join("{" + word + "}" for word in words[:MAX_TERMS])


def _owner(business_id: str, include_private: bool) -> str | None:
    """None matches no private chunk, so only public content comes back."""
    return business_id if include_private else None


async def meaning_search(
    reader: ReadDatabase, vector: Sequence[float], embed_model: str, business_id: str,
    include_private: bool, today: dt.date, limit: int = CANDIDATES,
) -> list[Row]:
    """Only vectors made by `embed_model`, the model that made the question's vector."""
    owner = _owner(business_id, include_private)
    params = {"query_vector": array.array("f", vector), "embed_model": embed_model,
              "business_id": owner, "today": today}
    return await reader.fetch_all(MEANING_SEARCH, params, limit, business_id=owner)


async def keyword_search(
    reader: ReadDatabase, terms: str, business_id: str, include_private: bool, today: dt.date,
    limit: int = CANDIDATES,
) -> list[Row]:
    if not terms:
        return []
    owner = _owner(business_id, include_private)
    params = {"terms": terms, "business_id": owner, "today": today}
    return await reader.fetch_all(KEYWORD_SEARCH, params, limit, business_id=owner)


async def benchmarks(
    reader: ReadDatabase, industry: str | None, country: str | None, today: dt.date, limit: int,
) -> list[Row]:
    """Live figures for the founder's industry plus the ones for every industry ("all"), for the
    founder's country and global ones. With no industry, only the "all" figures match."""
    params = {"industry": industry, "country": country or "GLOBAL", "today": today}
    return await reader.fetch_all(BENCHMARKS, params, limit)
