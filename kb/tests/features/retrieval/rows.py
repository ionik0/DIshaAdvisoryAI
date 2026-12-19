"""Rows shaped like the retrieval queries return them."""

from __future__ import annotations

import datetime as dt
from typing import Any

PUBLISHED = dt.date(2026, 12, 9)


def chunk(chunk_id: str, text: str, **tags: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "chunk_id": chunk_id, "collection": "playbooks", "title": f"Title {chunk_id}",
        "text": text, "industries": None, "plans": None, "agent_roles": None, "country": "IN",
        "city": None, "business_id": None, "published_on": PUBLISHED,
        "source_name": "Disha Advisory", "source_url": "https://disha-advisory-vert.vercel.app",
        "tag_type": "Disha Method",
    }
    row.update(tags)
    return row


def benchmark(metric: str, geography: str = "IN", year: int = 2026) -> dict[str, Any]:
    return {
        "benchmark_id": f"bm_damodaran_{year}_{geography.lower()}_saas-software_{metric}",
        "industry": "saas-software", "metric": metric, "value": "71.5", "unit": "percent",
        "year": year, "geography": geography, "indicative": 0, "published_on": PUBLISHED,
        "source_name": "Damodaran", "tag_type": "Benchmark figures",
    }
