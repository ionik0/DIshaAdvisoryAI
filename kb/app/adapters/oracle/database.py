"""Oracle adapter for the database ports: python-oracledb in thin mode (no Oracle client).

One small pool per role. Every call has a time limit: to connect, to wait for a connection,
and for each round trip. The read pool signs in as KB_READ, so the database itself refuses
writes even if code tried one. Each borrowed connection is told which business it works for
(Oracle's client identifier, read by the VPD policy); the value travels with the statement's
own round trip, so the privacy lock costs no extra trip.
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
    Role,
    check_list,
    check_read,
    check_write,
    configured_targets,
)
from app.core.ports import Params, Row, Step, WriteDatabase


class OracleDatabase(WriteDatabase):
    """See app/core/ports.py for what each method does."""

    def __init__(self, role: str, target: DbTarget, settings: Settings,
                 schema: str | None = None) -> None:
        self.role = role
        # Tables belong to KB_OWNER, not the signed-in user; the test user has its own tables.
        self._schema = schema or settings.db_kb_schema
        self._call_timeout_ms = round(settings.db_call_timeout_s * 1000)
        # Thin mode connects in the background; an unreachable DB fails on the first acquire().
        self._pool = oracledb.create_pool_async(
            dsn=target.dsn,
            user=target.user,
            password=target.password.get_secret_value(),
            min=1,
            max=settings.db_pool_max,
            increment=1,
            getmode=oracledb.POOL_GETMODE_TIMEDWAIT,
            wait_timeout=round(settings.db_timeout_s * 1000),
            tcp_connect_timeout=settings.db_timeout_s,
        )

    @asynccontextmanager
    async def _connection(self, business_id: str | None) -> AsyncIterator[oracledb.AsyncConnection]:
        """Borrow a connection; it goes back to the pool even after an error. The business is
        set on every borrow (empty for none), so a pooled connection never keeps the last
        caller's business."""
        try:
            connection = await self._pool.acquire()
        except oracledb.Error as exc:
            raise DatabaseUnavailableError(self.role, _error_code(exc)) from exc
        try:
            connection.call_timeout = self._call_timeout_ms
            connection.current_schema = self._schema
            connection.autocommit = True  # each statement commits in its own round trip
            connection.client_identifier = business_id or ""
            yield connection
        finally:
            await connection.close()

    async def fetch_one(self, sql: LiteralString, params: Params,
                        business_id: str | None = None) -> Row | None:
        check_read(sql)
        async with self._connection(business_id) as connection, connection.cursor() as cursor:
            await cursor.execute(sql, params, fetch_lobs=False)
            row = await cursor.fetchone()
            return None if row is None else _as_dicts(cursor, [row])[0]

    async def fetch_all(self, sql: LiteralString, params: Params, limit: int,
                        business_id: str | None = None) -> list[Row]:
        check_list(sql, limit)
        async with self._connection(business_id) as connection, connection.cursor() as cursor:
            cursor.prefetchrows = limit + 1  # all rows in the query's own round trip
            cursor.arraysize = limit
            await cursor.execute(sql, {**params, "limit": limit}, fetch_lobs=False)
            return _as_dicts(cursor, await cursor.fetchall())

    async def execute(self, sql: LiteralString, params: Params,
                      business_id: str | None = None) -> int:
        check_write(sql)
        async with self._connection(business_id) as connection, connection.cursor() as cursor:
            await cursor.execute(sql, params)
            return cursor.rowcount

    async def execute_many(self, sql: LiteralString, rows: Sequence[Params],
                           business_id: str | None = None) -> int:
        check_write(sql)
        if not rows:
            return 0
        async with self._connection(business_id) as connection, connection.cursor() as cursor:
            await cursor.executemany(sql, list(rows))
            return cursor.rowcount

    async def execute_batch(self, steps: Sequence[Step],
                            business_id: str | None = None) -> list[int]:
        for sql, _ in steps:
            check_write(sql)
        changed: list[int] = []
        async with self._connection(business_id) as connection:
            connection.autocommit = False
            try:
                async with connection.cursor() as cursor:
                    for sql, rows in steps:
                        if rows:
                            await cursor.executemany(sql, list(rows))
                        changed.append(cursor.rowcount if rows else 0)
                await connection.commit()
                return changed
            except BaseException:
                await connection.rollback()
                raise

    async def close(self) -> None:
        await self._pool.close(force=True)


def _as_dicts(cursor: oracledb.AsyncCursor, rows: list[Any]) -> list[Row]:
    columns = [column.name.lower() for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in rows]


def _error_code(exc: oracledb.Error) -> str:
    """Short code such as ORA-01017; never the full message, which can name the host."""
    details = exc.args[0] if exc.args else None
    return getattr(details, "full_code", "") or "unknown"


def open_databases(settings: Settings) -> tuple[OracleDatabase | None, OracleDatabase | None]:
    """(reader, writer) pools for the roles set up on this machine."""
    targets = configured_targets(settings)
    reader = OracleDatabase("read", targets["read"], settings) if "read" in targets else None
    writer = OracleDatabase("write", targets["write"], settings) if "write" in targets else None
    return reader, writer


def open_role(settings: Settings, role: Role) -> OracleDatabase | None:
    """One pool for a job: "owner" (backup: the privacy lock shows the owner every row), "read"
    (the public copy: the lock shows this role public rows only) or "test" (restore: works in
    KB_TEST's own tables, never KB_OWNER's)."""
    target = configured_targets(settings).get(role)
    if target is None:
        return None
    schema = target.user.upper() if role == "test" else None
    return OracleDatabase(role, target, settings, schema=schema)
