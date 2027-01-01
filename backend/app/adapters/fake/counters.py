"""In-memory Counters: for tests, and for local development without Redis (counts are kept in
this process only and reset on restart). Expiry is recorded but not enforced."""

from __future__ import annotations

from app.core.ports import Counters, CountersUnavailableError


class FakeCounters(Counters):
    def __init__(self, available: bool = True) -> None:
        self.values: dict[str, int] = {}
        self.expiry: dict[str, int] = {}
        self.available = available
        self.closed = False

    def _check(self) -> None:
        if not self.available:
            raise CountersUnavailableError("fake")

    async def increment_metrics(self, values: dict[str, int], ttl: int) -> None:
        self._check()
        for key, value in values.items():
            self.values[key] = self.values.get(key, 0) + value
            self.expiry.setdefault(key, ttl)

    async def read_metrics(self, keys: list[str]) -> list[int]:
        self._check()
        return [self.values.get(key, 0) for key in keys]

    async def add_one(self, key: str, expire_after_s: int) -> int:
        self._check()
        self.values[key] = self.values.get(key, 0) + 1
        self.expiry.setdefault(key, expire_after_s)
        return self.values[key]

    async def take_one_back(self, key: str) -> None:
        self._check()
        self.values[key] = max(0, self.values.get(key, 0) - 1)

    async def get(self, key: str) -> int:
        self._check()
        return self.values.get(key, 0)

    async def ping(self) -> None:
        self._check()

    async def close(self) -> None:
        self.closed = True
