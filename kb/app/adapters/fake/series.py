"""Fake statistics source: answers from a dict the test fills, records each call (tests only)."""

from __future__ import annotations

from app.core.ports import Observation, SeriesError, SeriesSource


class FakeSeriesSource(SeriesSource):
    def __init__(self, values: dict[tuple[str, ...], Observation | None] | None = None,
                 failing: frozenset[str] = frozenset()) -> None:
        self.values = values or {}  # keyed (series, geography), or (series, geography, row)
        self.failing = failing  # series codes that raise SeriesError
        self.calls: list[tuple[str, str, str | None]] = []
        self.closed = False

    async def latest(
        self, series: str, geography: str, row: str | None = None,
    ) -> Observation | None:
        self.calls.append((series, geography, row))
        if series in self.failing:
            raise SeriesError(f"{series} failed")
        return self.values.get((series, geography, row) if row else (series, geography))

    async def close(self) -> None:
        self.closed = True
