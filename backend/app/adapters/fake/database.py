"""Fake Database for tests: no real database, no network (CLAUDE.md rule 3 and Rule 0).

It checks every statement with the same SQL rules as the real adapter, records each call, and
answers from a queue the test fills, like Mockito's when(...).thenReturn(...):

    db = FakeDatabase()
    db.answers.append({"user_id": "u1"})   # the next call returns this row
    row = await db.fetch_one("SELECT user_id FROM users WHERE user_id = :id", {"id": "u1"})
    assert db.calls[0].params == {"id": "u1"}

Queue an exception to make the next call raise it, like thenThrow(...).
With an empty queue, calls answer None, [] or the number of rows given.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, LiteralString

from app.core.db import check_list, check_read, check_write
from app.core.ports import Database, Params, Row


@dataclass(frozen=True)
class Call:
    """One call the code under test made."""

    method: str
    sql: str
    params: Any


class FakeDatabase(Database):
    """In-memory stand-in for one logical database."""

    def __init__(self) -> None:
        self.calls: list[Call] = []
        self.answers: deque[Any] = deque()
        self.closed = False

    def _next_answer(self, default: Any) -> Any:
        if not self.answers:
            return default
        answer = self.answers.popleft()
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def fetch_one(self, sql: LiteralString, params: Params) -> Row | None:
        check_read(sql)
        self.calls.append(Call("fetch_one", sql, dict(params)))
        return self._next_answer(None)

    async def fetch_all(self, sql: LiteralString, params: Params, limit: int) -> list[Row]:
        check_list(sql, limit)
        self.calls.append(Call("fetch_all", sql, {**params, "limit": limit}))
        return self._next_answer([])

    async def execute(self, sql: LiteralString, params: Params) -> int:
        check_write(sql)
        self.calls.append(Call("execute", sql, dict(params)))
        return self._next_answer(1)

    async def execute_many(self, sql: LiteralString, rows: Sequence[Params]) -> int:
        check_write(sql)
        self.calls.append(Call("execute_many", sql, [dict(row) for row in rows]))
        return self._next_answer(len(rows))

    async def close(self) -> None:
        self.closed = True
