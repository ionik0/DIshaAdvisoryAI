"""Fake reranker: share of the query's words found in each text, no model (tests only)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from app.core.ports import Reranker

_WORD = re.compile(r"[a-z0-9]+")


class FakeReranker(Reranker):
    def __init__(self) -> None:
        self.calls = 0

    async def score(self, query: str, texts: Sequence[str]) -> list[float]:
        self.calls += 1
        wanted = set(_WORD.findall(query.lower()))
        if not wanted:
            return [0.0 for _ in texts]
        return [len(wanted & set(_WORD.findall(text.lower()))) / len(wanted) for text in texts]
