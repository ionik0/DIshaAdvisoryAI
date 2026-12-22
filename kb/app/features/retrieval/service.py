"""Retrieval: a question in, up to top_k cited passages and exact figures out.

The only entry point other features may call. No model writes text here: one embedding, two
searches, a reranker and fixed rules. When no KB passage passes the gate, the web fallback
(trusted sites only) is tried; found=False means neither had anything (answer layer 5).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import logging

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
from app.features.websearch.service import WebFallback, WebPassage

__all__ = ["Profile", "RetrieveRequest", "RetrieveResponse", "retrieve"]

log = logging.getLogger(__name__)

MAX_BENCHMARKS = 3
BENCHMARK_ROWS = 50
"""Rows read for the founder's industry and "all"; the question's words then pick the few."""


async def retrieve(
    reader: ReadDatabase, embedder: Embedder, reranker: Reranker, request: RetrieveRequest,
    request_id: str, today: dt.date, web: WebFallback | None = None,
    candidates: int = repository.CANDIDATES,
) -> RetrieveResponse:
    """KB passages first; only if none passes the gate, the web fallback (if set up)."""
    profile = request.profile
    vector = (await embedder.embed([request.query]))[0]
    terms = repository.keyword_terms(request.query)
    want_figures = request.include_benchmarks

    # Independent round trips run at the same time (Rule 37).
    by_meaning, by_keyword, figure_rows = await asyncio.gather(
        repository.meaning_search(
            reader, vector, request.business_id, request.include_private, today, candidates),
        repository.keyword_search(
            reader, terms, request.business_id, request.include_private, today, candidates),
        repository.benchmarks(reader, profile.industry, profile.country, today, BENCHMARK_ROWS)
        if want_figures else _nothing(),
    )

    passages = await _kb_passages(reranker, request, by_meaning, by_keyword, candidates)
    if not passages and web is not None:
        found = await web.find(request.query, reranker, today, request_id)
        passages = _web_passages(found, request.top_k, today)
    passage_tokens = sum(ranking.estimate_tokens(p.text) for p in passages)
    figures = _figures(figure_rows, request, ranking.TOKEN_CAP - passage_tokens)
    total = passage_tokens + sum(_figure_tokens(f) for f in figures)

    # Counts only: the question itself is never logged (it may hold personal data).
    log.info("retrieve", extra={"request_id": request_id, "passages": len(passages),
                                "benchmarks": len(figures), "tokens": total})
    return RetrieveResponse(request_id=request_id, found=bool(passages), passages=passages,
                            benchmarks=figures, total_tokens=total)


async def _nothing() -> list[Row]:
    return []


async def _kb_passages(reranker: Reranker, request: RetrieveRequest, by_meaning: list[Row],
                       by_keyword: list[Row], candidates: int) -> list[Passage]:
    rows = {row["chunk_id"]: row for row in (*by_meaning, *by_keyword)}
    fused = ranking.rrf([[r["chunk_id"] for r in by_meaning], [r["chunk_id"] for r in by_keyword]])
    boosts = {cid: ranking.boost(row, request.profile, request.agent_role)
              for cid, row in rows.items()}
    best = sorted(rows, key=lambda cid: fused[cid] * boosts[cid], reverse=True)[:candidates]
    if not best:
        return []

    scores = await reranker.score(request.query, [rows[cid]["text"] for cid in best])
    passed = [(score, rows[cid]) for score, cid in zip(scores, best, strict=True)
              if score >= GATE]
    passed.sort(key=lambda pair: pair[0] * boosts[pair[1]["chunk_id"]], reverse=True)
    chosen = ranking.fit(passed, lambda pair: pair[1]["text"], request.top_k)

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
    """[Web: site, date] tags. Without a publish date the tag says when it was retrieved, so an
    old page never looks new. A single media site is marked "not confirmed" and indicative."""
    chosen = ranking.fit(found, lambda p: p.text, top_k)
    tags = []
    for item in chosen:
        if item.published:
            tag = ranking.source_tag(TagType.WEB, item.site, item.published)
        else:
            tag = f"[{TagType.WEB}: {item.site}, retrieved {today:%b %Y}]"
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
        figure = BenchmarkFigure(
            label=ranking.source_tag(row["tag_type"], row["source_name"], row["published_on"]),
            benchmark_id=row["benchmark_id"],
            industry=row["industry"],
            metric=row["metric"],
            value=str(row["value"]),
            unit=row["unit"],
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
