"""One search for calls that ask the same thing at the same moment.

The board asks the KB once per executive, all at the same time, with the same question. The slow
part (embedding, database, reranker, web search) is the same for all of them, so it runs once and
every call waits for it. A backend retry after its time limit joins the search still running
instead of starting it again.

Nothing is kept once the search ends: this is not a cache, so no founder data stays in memory.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
from typing import Any, TypeVar

T = TypeVar("T")


class SharedWork:
    """Created once at startup (one process)."""

    def __init__(self) -> None:
        self._running: dict[str, asyncio.Task[Any]] = {}

    async def run(self, key: str, work: Callable[[], Coroutine[Any, Any, T]]) -> T:
        """The result of `work`, started only if the same key is not already running. The key
        must hold everything the result depends on, the business ID included."""
        task = self._running.get(key)
        if task is None:
            task = asyncio.create_task(work())
            self._running[key] = task
            task.add_done_callback(lambda done: self._finished(key, done))
        # shield: one caller giving up must not stop the search for the others.
        return await asyncio.shield(task)

    def _finished(self, key: str, task: asyncio.Task[Any]) -> None:
        self._running.pop(key, None)
        if not task.cancelled():
            task.exception()  # marks it as seen, in case every caller has already gone
