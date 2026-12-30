"""Web fallback: used only when nothing in the KB passes the gate (answer layers 2 to 4).

One Tavily search per new question, on trusted sites only, then the same reranker gate as KB
passages. Official sites win; media needs two different sites, or is marked as not confirmed.
Results are kept in memory for 24 hours (same question = no new search), except from sites
whose terms forbid caching (trusted.NO_CACHE), and are never saved to the KB (ANSWERS 111).
A shared daily cap keeps the free monthly quota from running out mid-month: when it is used
up, retrieval simply returns found=false (layer 5).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import re
import time
from collections import OrderedDict
from dataclasses import dataclass

from app.core.engines import GATE
from app.core.injection import steers_ai
from app.core.ports import Reranker, WebResult, WebSearch, WebSearchError
from app.features.websearch.trusted import DOMAINS, Trust, may_cache, trust_of

log = logging.getLogger(__name__)

MAX_RESULTS = 8
CACHE_SECONDS = 24 * 60 * 60
CACHE_SIZE = 500


@dataclass(frozen=True)
class WebPassage:
    site: str
    url: str
    title: str
    text: str
    published: dt.date | None
    score: float
    confirmed: bool  # official source, or two trusted media sites agree


class WebFallback:
    """Created once at startup; holds the cache and the day's search count (one process)."""

    def __init__(self, web: WebSearch, daily_cap: int) -> None:
        self._web = web
        self._daily_cap = daily_cap
        self._cache: OrderedDict[str, tuple[float, list[WebPassage]]] = OrderedDict()
        self._day: dt.date | None = None
        self._used = 0

    async def find(self, query: str, reranker: Reranker, today: dt.date,
                   request_id: str) -> list[WebPassage]:
        key = hashlib.sha256(" ".join(query.lower().split()).encode()).hexdigest()
        cached = self._cache.get(key)
        if cached and cached[0] > time.monotonic():
            self._cache.move_to_end(key)
            return cached[1]
        if not self._take_one(today):
            log.info("web search cap reached", extra={"request_id": request_id})
            return []
        try:
            hits = await self._web.search(query, DOMAINS, MAX_RESULTS)
        except WebSearchError as exc:
            log.warning("web search failed", extra={"request_id": request_id, "reason": str(exc)})
            return []
        passages = await _check_and_rank(query, hits, reranker)
        if all(may_cache(p.url) for p in passages):  # RBI and similar: shown once, never kept
            self._remember(key, passages)
        log.info("web search", extra={"request_id": request_id, "passages": len(passages)})
        return passages

    def _take_one(self, today: dt.date) -> bool:
        if self._day != today:
            self._day, self._used = today, 0
        if self._used >= self._daily_cap:
            return False
        self._used += 1
        return True

    def _remember(self, key: str, passages: list[WebPassage]) -> None:
        self._cache[key] = (time.monotonic() + CACHE_SECONDS, passages)
        self._cache.move_to_end(key)
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)

    async def close(self) -> None:
        await self._web.close()


async def _check_and_rank(
    query: str, hits: list[WebResult], reranker: Reranker,
) -> list[WebPassage]:
    """Trusted HTTPS hits with text, scored and gated; official first, media cross-checked. A page
    that tries to instruct the AI is dropped whole."""
    checked = []
    for hit in hits:
        trust = trust_of(hit.url)
        if trust is not None and hit.content.strip():
            if steers_ai(f"{hit.title}\n{hit.content}"):
                log.warning("web page dropped: it instructs the AI", extra={"site": trust[1]})
                continue
            checked.append((trust, hit))
    if not checked:
        return []
    scores = await reranker.score(query, [hit.content for _, hit in checked])
    passed = [(s, t, h) for s, (t, h) in zip(scores, checked, strict=True) if s >= GATE]
    passed.sort(key=lambda item: item[0], reverse=True)

    official = [item for item in passed if item[1][0] == Trust.OFFICIAL]
    chosen = official or passed
    pages = [(trust[1], hit.content) for _, trust, hit in chosen]
    confirmed = bool(official) or _sites_agree(pages)
    return [
        WebPassage(site=trust[1], url=hit.url, title=hit.title, text=hit.content.strip(),
                   published=hit.published, score=round(score, 4), confirmed=confirmed)
        for score, trust, hit in chosen
    ]


# A figure: a number, optionally with a unit that changes its meaning ("12%", "Rs 10 lakh").
_FIGURE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(%|percent|lakh|crore|million|billion)?", re.I)


def figures(text: str) -> frozenset[str]:
    """Figures in a text as "number unit" strings, e.g. {"10 lakh", "12 %"}. Years and plain
    small counts are kept too; agreement only needs one shared figure."""
    found = set()
    for number, unit in _FIGURE.findall(text):
        value = number.replace(",", "")
        unit = {"percent": "%"}.get(unit.lower(), unit.lower()) if unit else ""
        found.add(f"{value} {unit}".strip())
    return frozenset(found)


def _sites_agree(passages: list[tuple[str, str]]) -> bool:
    """Media counts as confirmed when two different sites say the same thing: when the pages
    carry figures, at least one figure must appear on two sites. Pages that disagree on every
    figure are a conflict: shown as "not confirmed", never as fact."""
    by_site: dict[str, set[str]] = {}
    for site, text in passages:
        by_site.setdefault(site, set()).update(figures(text))
    if len(by_site) < 2:
        return False
    with_figures = [found for found in by_site.values() if found]
    if len(with_figures) < 2:
        return True  # nothing to compare: two sites reporting it is enough
    seen: set[str] = set()
    for found in with_figures:
        if seen & found:
            return True
        seen |= found
    return False
