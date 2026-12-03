"""Oracle adapter for the Database port, using python-oracledb in thin mode (no Oracle client
install needed).

One small pool per logical database (CLAUDE.md rule 16). Every call has a time limit: to
connect, to wait for a free connection, and for each round trip to the database (rule 37).
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Any, LiteralString

import oracledb

from app.core.config import Settings
from app.core.db import (
    DatabaseUnavailableError,
    DbTarget,
    DuplicateRowError,
    check_list,
    check_read,
    check_write,
)
from app.core.ports import Database, Params, Row


class OracleDatabase(Database):
    """The Database port on one Oracle database. app/core/ports.py says what each method does."""

    def __init__(self, name: str, target: DbTarget, settings: Settings) -> None:
        self.name = name
        self._call_timeout_ms = round(settings.db_call_timeout_s * 1000)
        # Thin mode opens connections in the background, so this returns at once. If the
        # database can't be reached, the error comes from the first acquire().
        self._pool = oracledb.create_pool_async(
            dsn=target.dsn,
            user=target.user,
            password=target.password.get_secret_value(),
            min=1,
            max=settings.db_pool_max,
            increment=1,
            getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
            wait_timeout=round(settings.db_timeout_s * 1000),  # milliseconds
            tcp_connect_timeout=settings.db_timeout_s,  # seconds
        )

    @asynccontextmanager
    async def _connection(self) -> AsyncIterator[oracledb.AsyncConnection]:
        """Borrow a connection from the pool, like try-with-resources in Java. It goes back to
        the pool afterwards, even after an error."""
        try:
            connection = await self._pool.acquire()
        except oracledb.Error as exc:  # down, unreachable, wrong password, or no free connection
            raise DatabaseUnavailableError(self.name, _error_code(exc)) from exc
        try:
            connection.call_timeout = self._call_timeout_ms
            # Each statement commits in the same round trip that runs it, like JDBC's default.
            # There are no multi-statement transactions yet.
            connection.autocommit = True
            yield connection
        finally:
            await connection.close()

    async def fetch_one(self, sql: LiteralString, params: Params) -> Row | None:
        check_read(sql)
        async with self._connection() as connection, connection.cursor() as cursor:
            await cursor.execute(sql, params, fetch_decimals=True, fetch_lobs=False)
            row = await cursor.fetchone()
            return None if row is None else _as_dicts(cursor, [row])[0]

    async def fetch_all(self, sql: LiteralString, params: Params, limit: int) -> list[Row]:
        check_list(sql, limit)
        async with self._connection() as connection, connection.cursor() as cursor:
            # Bring back all `limit` rows in the same round trip as the query (rule 36).
            cursor.prefetchrows = limit + 1
            cursor.arraysize = limit
            binds = {**params, "limit": limit}
            await cursor.execute(sql, binds, fetch_decimals=True, fetch_lobs=False)
            return _as_dicts(cursor, await cursor.fetchall())

    async def execute(self, sql: LiteralString, params: Params) -> int:
        check_write(sql)
        async with self._connection() as connection, connection.cursor() as cursor:
            try:
                await cursor.execute(sql, params)
            except oracledb.IntegrityError as exc:
                if _error_code(exc) == "ORA-00001":  # unique key: the row already exists
                    raise DuplicateRowError(self.name) from exc
                raise
            return cursor.rowcount

    async def execute_many(self, sql: LiteralString, rows: Sequence[Params]) -> int:
        check_write(sql)
        if not rows:
            return 0
        async with self._connection() as connection, connection.cursor() as cursor:
            await cursor.executemany(sql, list(rows))
            return cursor.rowcount

    async def close(self) -> None:
        await self._pool.close(force=True)


def _as_dicts(cursor: oracledb.AsyncCursor, rows: list[Any]) -> list[Row]:
    """Turn row tuples into dicts keyed by lower-case column name."""
    columns = [column.name.lower() for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in rows]


def _error_code(exc: oracledb.Error) -> str:
    """The driver's short error code, such as ORA-01017 or DPY-6005. The full message is not
    passed on, because it can name the host."""
    details = exc.args[0] if exc.args else None
    return getattr(details, "full_code", "") or "unknown"
