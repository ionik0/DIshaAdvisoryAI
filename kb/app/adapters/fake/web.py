"""Fake web search: answers from a list the test fills, records each query (tests only)."""

from __future__ import annotations

from collections.abc import Sequence

from app.core.ports import WebResult, WebSearch


class FakeWebSearch(WebSearch):
    def __init__(self, results: Sequence[WebResult] = (), error: Exception | None = None) -> None:
        self.results = list(results)
        self.error = error
        self.queries: list[tuple[str, tuple[str, ...]]] = []
        self.closed = False

    async def search(self, query: str, domains: Sequence[str], max_results: int) -> list[WebResult]:
        self.queries.append((query, tuple(domains)))
        if self.error is not None:
            raise self.error
        return self.results[:max_results]

    async def close(self) -> None:
        self.closed = True
