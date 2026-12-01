"""Ports: small interfaces for external dependencies.

Feature code depends only on these Protocols, never on a concrete library. Concrete adapters
live in ``app/adapters/<kind>/`` and are picked by config (CLAUDE.md slice rule 2).
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class Database(Protocol):
    """One logical database (alpha, stage1..stage4, maint) and its connection pool.

    ``connect()`` and ``transaction()`` yield a SQLAlchemy ``AsyncConnection`` for the real
    adapter. Repositories write SQLAlchemy Core queries against it; every query on client data
    filters by ``business_id`` (rule 9).
    """

    name: str

    def connect(self) -> AbstractAsyncContextManager[Any]:
        """A pooled connection for reads. Nothing is committed unless you commit."""
        ...

    def transaction(self) -> AbstractAsyncContextManager[Any]:
        """A pooled connection inside a transaction: committed on success, rolled back on error."""
        ...

    async def ping(self) -> None:
        """Run a trivial query. Raises if the database cannot be reached."""
        ...

    async def close(self) -> None:
        """Close every pooled connection (on app shutdown)."""
        ...
