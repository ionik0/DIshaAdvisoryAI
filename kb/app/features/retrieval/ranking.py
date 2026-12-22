"""Pure ranking steps (no I/O), so each one is tested on its own.

Order of work: merge the two searches (RRF) -> boost by the founder's profile -> rerank ->
quality gate (GATE in app/core/engines.py) -> token cap. No model writes text here (K4).
"""

from __future__ import annotations

import datetime as dt
import math
import re
from collections.abc import Callable, Iterable, Sequence
from decimal import ROUND_HALF_UP, Decimal
from typing import TypeVar

from app.core.ports import Row
from app.core.vocab import COLLECTION_TAG, CURRENCIES, GLOBAL, Collection, TagType
from app.features.retrieval.models import Profile

RRF_K = 60
"""Standard RRF constant: a row's score is the sum of 1 / (RRF_K + rank) over the searches."""

TOKEN_CAP = 1000
"""Most tokens the KB may add to one agent call (BOARD.md context budget)."""

MATCH, MISMATCH = 1.15, 0.85
"""Boost when a tag matches the founder, and the cut when the row is tagged for others."""
FOREIGN, OWN_DOCUMENT, SAME_CITY = 0.7, 1.2, 1.1

CRORE, MILLION = Decimal(10_000_000), Decimal(1_000_000)

_WORD = re.compile(r"[a-z0-9]+")
T = TypeVar("T")


def rrf(rankings: Iterable[Sequence[str]], k: int = RRF_K) -> dict[str, float]:
    """Reciprocal rank fusion: ids both searches rank high end up on top."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, start=1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank)
    return scores


def _tagged(tags: str | None, value: str | None) -> float:
    """1.0 if the row is for everyone or nothing is known; else a match or a mismatch."""
    if not tags or value is None:
        return 1.0
    return MATCH if f",{value}," in tags else MISMATCH


def boost(row: Row, profile: Profile, agent_role: str | None) -> float:
    """How much better this row fits the founder. Ranks only: nothing is filtered out."""
    factor = _tagged(row["industries"], profile.industry)
    factor *= _tagged(row["plans"], profile.plan)
    factor *= _tagged(row["agent_roles"], agent_role)
    country = row["country"]
    if profile.country and country:
        if country == profile.country:
            factor *= MATCH
        elif country != GLOBAL:
            factor *= FOREIGN
    if profile.city and row["city"] == profile.city:
        factor *= SAME_CITY
    if row["business_id"]:
        factor *= OWN_DOCUMENT
    return factor


def estimate_tokens(text: str) -> int:
    """About 4 tokens per 3 words (bge-m3 and the Groq models are close to this for English)."""
    return math.ceil(len(text.split()) * 4 / 3)


def tag_type(row: Row) -> str:
    """Founder's own documents, else the collection's fixed tag, else the source's tag."""
    if row["business_id"]:
        return TagType.YOUR_DOCUMENTS
    return COLLECTION_TAG.get(Collection(row["collection"])) or row["tag_type"]


def source_name(row: Row) -> str:
    """A founder's document is named by its (redacted) file name, so they can tell which one;
    everything else by its source."""
    return row["title"] if row["business_id"] else row["source_name"]


def source_tag(kind: str, source_name: str, published: dt.date) -> str:
    """[<Type>: <Source name>, <Mon YYYY>]"""
    return f"[{kind}: {source_name}, {published:%b %Y}]"


def fit(items: Sequence[T], text_of: Callable[[T], str], top_k: int) -> list[T]:
    """The first items, in order, that fit the token cap: at most top_k of them. A passage too
    long for what is left is skipped, so a shorter one after it may still fit."""
    chosen: list[T] = []
    tokens = 0
    for item in items:
        cost = estimate_tokens(text_of(item))
        if tokens + cost > TOKEN_CAP:
            continue
        chosen.append(item)
        tokens += cost
        if len(chosen) == top_k:
            break
    return chosen


def number_repeats(labels: Sequence[str]) -> list[str]:
    """Second and later copies of a tag get a number, so each citation points to one passage."""
    seen: dict[str, int] = {}
    numbered = []
    for label in labels:
        seen[label] = seen.get(label, 0) + 1
        numbered.append(label if seen[label] == 1 else f"{label[:-1]} ({seen[label]})]")
    return numbered


def readable(value: object, unit: str) -> tuple[str, str]:
    """A figure as people write it: 2.3988 percent -> "2.4", 1463865525 count -> "146.4 crore".
    Agents copy the number as sent, so it matches the backend's number check. The database keeps
    the exact value. Rounding: whole numbers from 100, else one decimal (two for small numbers,
    ratios and multiples)."""
    number = Decimal(str(value))
    if unit in ("count", "INR") and abs(number) >= CRORE:
        number, unit = number / CRORE, "crore" if unit == "count" else "crore INR"
        places = 1
    elif unit in CURRENCIES and abs(number) >= MILLION:
        number, unit = number / MILLION, f"million {unit}"
        places = 1
    elif abs(number) >= 100:
        places = 0
    elif abs(number) < 1 or unit in ("ratio", "multiple"):
        places = 2
    else:
        places = 1
    text = f"{number.quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):f}"
    return (text.rstrip("0").rstrip(".") if "." in text else text), unit


def query_words(query: str) -> frozenset[str]:
    return frozenset(_WORD.findall(query.lower()))


def pick_benchmarks(rows: Sequence[Row], words: frozenset[str], country: str | None,
                    limit: int) -> list[Row]:
    """Figures whose metric the question names, one per metric: the founder's own country
    first, then global; rows arrive newest year first."""
    best: dict[str, Row] = {}
    for row in rows:
        metric_words = {w for w in row["metric"].split("-") if len(w) > 2}
        if not metric_words & words:
            continue
        current = best.get(row["metric"])
        if current is None or (current["geography"] != country and row["geography"] == country):
            best[row["metric"]] = row
    return list(best.values())[:limit]
