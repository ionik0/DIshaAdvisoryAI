"""In-memory stand-in for a database. Tests use it so they never touch a real one (rule 3)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings


class FakeDatabaseDownError(ConnectionError):
    """Raised by a FakeDatabase set to ``healthy = False``."""


@dataclass
class FakeConnection:
    """Records every statement it is given instead of running it."""

    executed: list[tuple[Any, Any]] = field(default_factory=list)
    committed: bool = False

    async def execute(self, statement: Any, parameters: Any = None) -> None:
        """Remember the statement and its parameters."""
        self.executed.append((statement, parameters))


class FakeDatabase:
    """Behaves like ``app.core.ports.Database``. Set ``healthy = False`` to simulate an outage."""

    def __init__(self, name: str, dsn: str = "") -> None:
        self.name = name
        self.dsn = dsn
        self.healthy = True
        self.closed = False
        self.pings = 0
        self.connections: list[FakeConnection] = []

    def _check(self) -> None:
        if not self.healthy:
            raise FakeDatabaseDownError(f"fake database '{self.name}' is down")

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[FakeConnection]:
        """A fresh FakeConnection."""
        self._check()
        conn = FakeConnection()
        self.connections.append(conn)
        yield conn

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[FakeConnection]:
        """A FakeConnection marked committed when the block ends without an error."""
        async with self.connect() as conn:
            yield conn
            conn.committed = True

    async def ping(self) -> None:
        """Count the ping; raise when unhealthy."""
        self.pings += 1
        self._check()

    async def close(self) -> None:
        """Mark closed."""
        self.closed = True


def build(name: str, dsn: str, settings: Settings) -> FakeDatabase:
    """Factory used when ``DB_ADAPTER=fake``."""
    return FakeDatabase(name, dsn)
