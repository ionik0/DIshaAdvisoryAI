"""Fake database for tests: no real database, no network (Rule 0, K17).

Checks every statement with the same SQL rules as the real adapter, records each call, and
answers from a queue the test fills (like Mockito's thenReturn / thenThrow):

    db = FakeDatabase()
    db.answers.append({"chunk_id": "c1"})
    row = await db.fetch_one("SELECT chunk_id FROM kb_chunks WHERE chunk_id = :id", {"id": "c1"})
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, LiteralString

from app.core.db import check_list, check_read, check_write
from app.core.ports import Params, Row, Step, WriteDatabase


@dataclass(frozen=True)
class Call:
    method: str
    sql: str
    params: Any
    business_id: str | None = None  # the business the real database would be told about


class FakeDatabase(WriteDatabase):
    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.answers: deque[Any] = deque()
        self.saved: dict[str, list[dict[str, Any]]] = {}  # table -> rows saved by batches
        self.closed = False

    def _next(self, default: Any) -> Any:
        if not self.answers:
            return default
        answer = self.answers.popleft()
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def fetch_one(self, sql: LiteralString, params: Params,
                        business_id: str | None = None) -> Row | None:
        check_read(sql)
        self.calls.append(Call("fetch_one", sql, dict(params), business_id))
        return self._next(None)

    async def fetch_all(self, sql: LiteralString, params: Params, limit: int,
                        business_id: str | None = None) -> list[Row]:
        check_list(sql, limit)
        self.calls.append(Call("fetch_all", sql, {**params, "limit": limit}, business_id))
        return self._next([])

    async def execute(self, sql: LiteralString, params: Params,
                      business_id: str | None = None) -> int:
        check_write(sql)
        self.calls.append(Call("execute", sql, dict(params), business_id))
        return self._next(1)

    async def execute_many(self, sql: LiteralString, rows: Sequence[Params],
                           business_id: str | None = None) -> int:
        check_write(sql)
        self.calls.append(Call("execute_many", sql, [dict(r) for r in rows], business_id))
        return self._next(len(rows))

    async def execute_batch(self, steps: Sequence[Step],
                            business_id: str | None = None) -> list[int]:
        """Checks every step first, then either saves all of them or (if an exception is
        queued) none, like a rolled-back transaction. Returns the queued list of row counts,
        or one count per row given."""
        for sql, _ in steps:
            check_write(sql)
        answer = self._next(None)  # a queued exception means the transaction failed
        for sql, rows in steps:
            self.calls.append(Call("execute_batch", sql, [dict(r) for r in rows], business_id))
            self.saved.setdefault(_table(sql), []).extend(dict(r) for r in rows)
        return answer if isinstance(answer, list) else [len(rows) for _, rows in steps]

    async def close(self) -> None:
        self.closed = True


def _table(sql: str) -> str:
    """The table a write targets: the word after INTO, UPDATE, MERGE INTO or DELETE FROM."""
    words = sql.replace("(", " ").split()
    for i, word in enumerate(words[:-1]):
        if word.upper() in {"INTO", "UPDATE", "FROM"}:
            return words[i + 1].lower()
    return "?"
