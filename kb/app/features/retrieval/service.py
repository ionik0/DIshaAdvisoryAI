"""Retrieval: a question in, up to top_k cited passages and rounded figures out.

The only entry point other features may call. No model writes text here: one embedding, two
searches, a reranker and fixed rules. When no KB passage passes the gate, the web fallback
(trusted sites only) is tried; found=False means neither had anything (answer layer 5).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging
import time
from collections.abc import Coroutine
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from app.core.engines import GATE
from app.core.ports import Embedder, ReadDatabase, Reranker, Row
from app.core.vocab import TagType
from app.features.retrieval import ranking, repository
from app.features.retrieval.models import (
    BenchmarkFigure,
    Passage,
    Profile,
    RetrieveRequest,
    RetrieveResponse,
    Source,
)
from app.features.retrieval.shared import SharedWork
from app.features.websearch.service import WebFallback, WebPassage

__all__ = ["Profile", "RetrieveRequest", "RetrieveResponse", "SharedWork", "retrieve",
           "score_candidates"]

log = logging.getLogger(__name__)

MAX_BENCHMARKS = 3
BENCHMARK_ROWS = 50
"""Rows read for the founder's industry and "all"; the question's words then pick the few."""


@dataclass(frozen=True)
class _Found:
    """What one search found, before it is ordered for one agent."""

    scored: list[tuple[float, Row]]  # KB passages that passed the gate, with their scores
    web: list[WebPassage]  # only when no KB passage passed
    figures: list[Row]


async def retrieve(
    reader: ReadDatabase, embedder: Embedder, reranker: Reranker, request: RetrieveRequest,
    request_id: str, today: dt.date, web: WebFallback | None = None,
    candidates: int = repository.CANDIDATES, shared: SharedWork | None = None,
) -> RetrieveResponse:
    """KB passages first; only if none passes the gate, the web fallback (if set up).
    With `shared`, calls that differ only in agent_role or top_k use one search."""

    def search() -> Coroutine[Any, Any, _Found]:
        return _search(reader, embedder, reranker, request, request_id, today, web, candidates)

    if shared is None:
        found = await search()
    else:
        # Everything the search depends on, the business ID included, so one founder's private
        # passages can never reach another business.
        same = request.model_dump_json(exclude={"agent_role", "top_k"})
        found = await shared.run(f"{today}|{candidates}|{same}", search)

    passages = _kb_passages(found.scored, request) or _web_passages(found.web, request.top_k, today)
    passage_tokens = sum(ranking.estimate_tokens(p.text) for p in passages)
    figures = _figures(found.figures, request, ranking.TOKEN_CAP - passage_tokens)
    total = passage_tokens + sum(_figure_tokens(f) for f in figures)

    # Counts only: the question itself is never logged (it may hold personal data).
    log.info("retrieve", extra={"request_id": request_id, "passages": len(passages),
                                "benchmarks": len(figures), "tokens": total})
    return RetrieveResponse(request_id=request_id, found=bool(passages), passages=passages,
                            benchmarks=figures, total_tokens=total)


async def _search(
    reader: ReadDatabase, embedder: Embedder, reranker: Reranker, request: RetrieveRequest,
    request_id: str, today: dt.date, web: WebFallback | None, candidates: int,
) -> _Found:
    """The slow part. It must not use agent_role or top_k: calls that differ in them share it."""
    profile = request.profile
    marks = [time.perf_counter()]
    vector = (await embedder.embed([request.query]))[0]
    marks.append(time.perf_counter())
    terms = repository.keyword_terms(request.query)

    # Independent round trips run at the same time (Rule 37).
    by_meaning, by_keyword, figure_rows = await asyncio.gather(
        repository.meaning_search(
            reader, vector, embedder.version, request.business_id, request.include_private, today,
            candidates),
        repository.keyword_search(
            reader, terms, request.business_id, request.include_private, today, candidates),
        repository.benchmarks(reader, profile.industry, profile.country, today, BENCHMARK_ROWS)
        if request.include_benchmarks else _nothing(),
    )
    marks.append(time.perf_counter())

    scored = await score_candidates(
        reranker, request.query, profile, by_meaning, by_keyword, candidates)
    marks.append(time.perf_counter())
    best = max((score for score, _ in scored), default=None)
    scored = [pair for pair in scored if pair[0] >= GATE]
    pages: list[WebPassage] = []
    if web is not None and not ranking.fit(scored, _text, 1):
        pages = await web.find(request.query, reranker, today, request_id)
    marks.append(time.perf_counter())

    # Where the time went and how good the best match was: a falling best_score over the weeks
    # means founders ask about things the KB doesn't cover. Never the question itself.
    embed_ms, db_ms, rerank_ms, web_ms = (
        round((end - start) * 1000, 1) for start, end in pairwise(marks))
    log.info("search", extra={
        "request_id": request_id, "embed_ms": embed_ms, "db_ms": db_ms, "rerank_ms": rerank_ms,
        "web_ms": web_ms, "best_score": None if best is None else round(best, 4),
        "passed": len(scored), "web_pages": len(pages), "embed_model": embedder.version})
    return _Found(scored=scored, web=pages, figures=figure_rows)


async def _nothing() -> list[Row]:
    return []


def _text(pair: tuple[float, Row]) -> str:
    return pair[1]["text"]


async def score_candidates(
    reranker: Reranker, query: str, profile: Profile, by_meaning: list[Row],
    by_keyword: list[Row], candidates: int = repository.CANDIDATES,
) -> list[tuple[float, Row]]:
    """The best candidates of both searches with their reranker scores, before the gate.
    scripts/eval_offline.py calls this too, so the eval measures the search founders get."""
    rows = {row["chunk_id"]: row for row in (*by_meaning, *by_keyword)}
    fused = ranking.rrf([[r["chunk_id"] for r in by_meaning], [r["chunk_id"] for r in by_keyword]])
    best = sorted(rows, reverse=True, key=lambda cid: fused[cid] * ranking.boost(
        rows[cid], profile, None))[:candidates]
    if not best:
        return []
    scores = await reranker.score(query, [rows[cid]["text"] for cid in best])
    return [(score, rows[cid]) for score, cid in zip(scores, best, strict=True)]


def _kb_passages(scored: list[tuple[float, Row]], request: RetrieveRequest) -> list[Passage]:
    """The passages for this agent: ordered by score and fit, within top_k and the token cap."""
    ordered = sorted(scored, reverse=True, key=lambda pair: pair[0] * ranking.boost(
        pair[1], request.profile, request.agent_role))
    chosen = ranking.fit(ordered, _text, request.top_k)

    labels = ranking.number_repeats([
        ranking.source_tag(ranking.tag_type(row), ranking.source_name(row), row["published_on"])
        for _, row in chosen
    ])
    return [
        Passage(
            label=label,
            chunk_id=row["chunk_id"],
            text=row["text"],
            score=round(score, 4),
            collection=row["collection"],
            source=Source(name=row["source_name"], url=row["source_url"],
                          published=row["published_on"]),
        )
        for label, (score, row) in zip(labels, chosen, strict=True)
    ]


def _web_passages(found: list[WebPassage], top_k: int, today: dt.date) -> list[Passage]:
    """[Web: site, date] tags. Without a publish date the tag says "(retrieved)" and that date, so
    an old page never looks new. The date stays last, alone after the comma, as in every other
    tag: the backend's number check reads tags that way. A single media site is
    marked "not confirmed" and indicative."""
    chosen = ranking.fit(found, lambda p: p.text, top_k)
    tags = []
    for item in chosen:
        if item.published:
            tag = ranking.source_tag(TagType.WEB, item.site, item.published)
        else:
            tag = ranking.source_tag(TagType.WEB, f"{item.site} (retrieved)", today)
        tags.append(tag if item.confirmed else tag[:-1] + ", not confirmed]")
    return [
        Passage(
            label=label,
            chunk_id="web_" + hashlib.sha256(item.url.encode()).hexdigest()[:16],
            text=item.text,
            score=item.score,
            collection="web",
            source=Source(name=item.site, url=item.url, published=item.published, retrieved=today),
            source_type="web",
            indicative=not item.confirmed,
        )
        for label, item in zip(ranking.number_repeats(tags), chosen, strict=True)
    ]


def _figures(rows: list[Row], request: RetrieveRequest, budget: int) -> list[BenchmarkFigure]:
    picked = ranking.pick_benchmarks(rows, ranking.query_words(request.query),
                                     request.profile.country, MAX_BENCHMARKS)
    figures = []
    for row in picked:
        value, unit = ranking.readable(row["value"], row["unit"])
        figure = BenchmarkFigure(
            label=ranking.source_tag(row["tag_type"], row["source_name"], row["published_on"]),
            benchmark_id=row["benchmark_id"],
            industry=row["industry"],
            metric=row["metric"],
            value=value,
            unit=unit,
            year=int(row["year"]),
            source=row["source_name"],
            indicative=bool(row["indicative"]),
        )
        cost = _figure_tokens(figure)
        if cost > budget:
            break
        budget -= cost
        figures.append(figure)
    return figures


def _figure_tokens(figure: BenchmarkFigure) -> int:
    return ranking.estimate_tokens(
        f"{figure.label} {figure.metric} {figure.value} {figure.unit} {figure.year}")
