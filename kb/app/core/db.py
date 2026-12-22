"""The kb database by logical name and role, and the SQL rules every adapter checks.

Only this file turns settings into connection targets, so moving the database means changing
env vars, not code. Roles follow least privilege: "read" (KB_READ) for /retrieve and /ask,
"write" (KB_WRITE) for ingestion, "owner" (KB_OWNER) for migrations only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from fastapi import Request
from pydantic import SecretStr

from app.core.config import Settings
from app.core.ports import ReadDatabase, WriteDatabase

Role = Literal["read", "write", "owner", "test"]


class DatabaseUnavailableError(Exception):
    """Not set up here, or unreachable. The API answers 503. ``reason`` is a short code."""

    def __init__(self, role: str, reason: str) -> None:
        super().__init__(f"kb database ({role}) unavailable: {reason}")


@dataclass(frozen=True)
class DbTarget:
    """Where the database is and how to sign in. Never logged."""

    dsn: str
    user: str
    password: SecretStr


def configured_targets(settings: Settings) -> dict[Role, DbTarget]:
    """Role -> target for each role with a user set. Empty when DB_KB_DSN is empty.

    Raises ValueError (stops startup) when a user is set without a password (fail closed).
    """
    s = settings
    if not s.db_kb_dsn:
        return {}
    every: dict[Role, tuple[str, SecretStr]] = {
        "read": (s.db_kb_read_user, s.db_kb_read_password),
        "write": (s.db_kb_write_user, s.db_kb_write_password),
        "owner": (s.db_kb_owner_user, s.db_kb_owner_password),
        "test": (s.db_kb_test_user, s.db_kb_test_password),
    }
    targets: dict[Role, DbTarget] = {}
    for role, (user, password) in every.items():
        if not user:
            continue
        if not password.get_secret_value():
            raise ValueError(f"DB_KB_{role.upper()}_USER is set without its password.")
        targets[role] = DbTarget(s.db_kb_dsn, user, password)
    return targets


@dataclass
class Databases:
    """The pools opened at startup. The owner role is never opened by the service."""

    reader: ReadDatabase | None = None
    writer: WriteDatabase | None = None

    async def close(self) -> None:
        for database in (self.reader, self.writer):
            if database is not None:
                await database.close()


def get_reader(request: Request) -> ReadDatabase:
    """FastAPI dependency: the read-only database, or 503."""
    reader = request.app.state.databases.reader
    if reader is None:
        raise DatabaseUnavailableError("read", "not set up here")
    return reader


def get_writer(request: Request) -> WriteDatabase:
    """FastAPI dependency: the write database (ingestion only), or 503."""
    writer = request.app.state.databases.writer
    if writer is None:
        raise DatabaseUnavailableError("write", "not set up here")
    return writer


# --- SQL rules: a safety net that catches mistakes in tests, not a SQL parser ----------------

MAX_ROWS = 1000
"""Most rows one list query may return."""

_FIRST_WORD = re.compile(r"\s*([A-Za-z]+)")
_WHERE = re.compile(r"\bWHERE\b", re.IGNORECASE)
_LIMIT = re.compile(r"\bFETCH\s+(FIRST|NEXT)\s+:limit\s+ROWS\s+ONLY\b", re.IGNORECASE)


class UnsafeSqlError(ValueError):
    """A statement broke a SQL rule: always a bug in our code."""


def _first_word(sql: str) -> str:
    match = _FIRST_WORD.match(sql)
    return match.group(1).upper() if match else ""


def check_read(sql: str) -> None:
    if _first_word(sql) not in {"SELECT", "WITH"}:
        raise UnsafeSqlError("A read must start with SELECT or WITH.")


def check_list(sql: str, limit: int) -> None:
    check_read(sql)
    if not _LIMIT.search(sql):
        raise UnsafeSqlError("A list query must end with FETCH FIRST :limit ROWS ONLY.")
    if not 1 <= limit <= MAX_ROWS:
        raise UnsafeSqlError(f"limit must be between 1 and {MAX_ROWS}.")


def check_write(sql: str) -> None:
    """INSERT, UPDATE, DELETE or MERGE only; UPDATE and DELETE need a WHERE. DDL is refused:
    tables change only through migrations (Rule 0)."""
    word = _first_word(sql)
    if word not in {"INSERT", "UPDATE", "DELETE", "MERGE"}:
        raise UnsafeSqlError("A write must start with INSERT, UPDATE, DELETE or MERGE.")
    if word in {"UPDATE", "DELETE"} and not _WHERE.search(sql):
        raise UnsafeSqlError(f"{word} without WHERE could change every row.")


# The daily keep-alive: an Always Free Autonomous Database stops after 7 days without use.
KEEP_ALIVE = "SELECT 1 AS ok FROM dual"


async def ping(reader: ReadDatabase) -> bool:
    """True when the database answers one tiny query."""
    row = await reader.fetch_one(KEEP_ALIVE, {})
    return row is not None and row.get("ok") == 1
