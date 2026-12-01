"""Databases by logical name, and the SQL rules every database adapter checks.

Code names a database only by its logical name: alpha, stage1-stage4 or maint (CLAUDE.md rule
12). This file is the only place that turns a name into connection settings (DB_ALPHA_DSN,
DB_ALPHA_USER, DB_ALPHA_PASSWORD, ...), so moving a database to another server or account means
changing env vars, not code. The kb database belongs to the kb/ service, which the backend calls
over HTTP, so it is not listed here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from fastapi import Request
from pydantic import SecretStr

from app.core.config import Settings
from app.core.ports import Database

DbName = Literal["alpha", "stage1", "stage2", "stage3", "stage4", "maint"]
DB_NAMES: frozenset[str] = frozenset({"alpha", "stage1", "stage2", "stage3", "stage4", "maint"})


class DatabaseUnavailableError(Exception):
    """A database is not set up on this machine, or can't be reached right now.

    The API answers 503 (app/core/security.py). The reason is a short code for the log, such
    as ORA-01017; never a host name or a password.
    """

    def __init__(self, name: str, reason: str) -> None:
        super().__init__(f"Database {name} is unavailable ({reason}).")
        self.name = name
        self.reason = reason


# --- where each database is ---------------------------------------------------------------


@dataclass(frozen=True)
class DbTarget:
    """Where one database is and how to sign in to it. Never logged."""

    dsn: str
    user: str
    password: SecretStr


def configured_targets(settings: Settings) -> dict[DbName, DbTarget]:
    """Logical name -> target, for each database whose DSN is set on this machine.

    Raises ValueError, which stops the app at startup, when a DSN is set without its user or
    password (fail closed).
    """
    s = settings
    every: dict[DbName, tuple[str, str, SecretStr]] = {
        "alpha": (s.db_alpha_dsn, s.db_alpha_user, s.db_alpha_password),
        "stage1": (s.db_stage1_dsn, s.db_stage1_user, s.db_stage1_password),
        "stage2": (s.db_stage2_dsn, s.db_stage2_user, s.db_stage2_password),
        "stage3": (s.db_stage3_dsn, s.db_stage3_user, s.db_stage3_password),
        "stage4": (s.db_stage4_dsn, s.db_stage4_user, s.db_stage4_password),
        "maint": (s.db_maint_dsn, s.db_maint_user, s.db_maint_password),
    }
    targets: dict[DbName, DbTarget] = {}
    for name, (dsn, user, password) in every.items():
        if not dsn:
            continue
        if not user or not password.get_secret_value():
            env = f"DB_{name.upper()}"
            raise ValueError(f"{env}_DSN is set, so {env}_USER and {env}_PASSWORD are needed too.")
        targets[name] = DbTarget(dsn=dsn, user=user, password=password)
    return targets


# --- the open databases -------------------------------------------------------------------


class Databases:
    """Logical name -> Database, for the databases set up on this machine.

    Opened at startup (app/core/container.py) and closed at shutdown. Routes get it through the
    get_databases dependency, so a test can hand the app fakes instead.
    """

    def __init__(self, by_name: dict[DbName, Database]) -> None:
        self._by_name = by_name

    def get(self, name: DbName) -> Database:
        """The database for a logical name.

        Raises ValueError for a name that doesn't exist (a bug in our code), and
        DatabaseUnavailableError (503) for one that is not set up on this machine.
        """
        if name not in DB_NAMES:
            raise ValueError(f"Unknown database name {name!r}.")
        database = self._by_name.get(name)
        if database is None:
            raise DatabaseUnavailableError(name, "not set up here")
        return database

    async def close(self) -> None:
        """Close every pool. Called once, at shutdown."""
        for database in self._by_name.values():
            await database.close()


def get_databases(request: Request) -> Databases:
    """FastAPI dependency: the databases opened at startup.

    A route asks for it with ``databases: Annotated[Databases, Depends(get_databases)]``.
    Tests replace it with ``app.dependency_overrides[get_databases] = ...``.
    """
    return request.app.state.databases


# --- SQL rules ----------------------------------------------------------------------------
# Every adapter (the real one and the fake) runs these before a statement. They catch mistakes
# early, in tests. They are a safety net, not a SQL parser: code review still applies.

MAX_ROWS = 1000
"""Most rows one list query may return (rule 36). Longer lists are read page by page."""

_READS = frozenset({"SELECT", "WITH"})
_WRITES = frozenset({"INSERT", "UPDATE", "DELETE", "MERGE"})
_FIRST_WORD = re.compile(r"\s*([A-Za-z]+)")
_WHERE = re.compile(r"\bWHERE\b", re.IGNORECASE)
_LIMIT = re.compile(r"\bFETCH\s+(FIRST|NEXT)\s+:limit\s+ROWS\s+ONLY\b", re.IGNORECASE)


class UnsafeSqlError(ValueError):
    """A statement broke a SQL rule. Always a bug in our code, never something a user did."""


def _first_word(sql: str) -> str:
    match = _FIRST_WORD.match(sql)
    return match.group(1).upper() if match else ""


def check_read(sql: str) -> None:
    """A read starts with SELECT or WITH."""
    if _first_word(sql) not in _READS:
        raise UnsafeSqlError("A read must start with SELECT or WITH.")


def check_list(sql: str, limit: int) -> None:
    """A list read also ends with FETCH FIRST :limit ROWS ONLY, and 1 <= limit <= MAX_ROWS."""
    check_read(sql)
    if not _LIMIT.search(sql):
        raise UnsafeSqlError("A list query must end with FETCH FIRST :limit ROWS ONLY.")
    if not 1 <= limit <= MAX_ROWS:
        raise UnsafeSqlError(f"limit must be between 1 and {MAX_ROWS}.")


def check_write(sql: str) -> None:
    """A write starts with INSERT, UPDATE, DELETE or MERGE, and UPDATE or DELETE has a WHERE.

    Everything else is refused, including CREATE, ALTER, DROP, TRUNCATE, GRANT and PL/SQL
    blocks: tables change only through reviewed migrations (CLAUDE.md Rule 0).
    """
    word = _first_word(sql)
    if word not in _WRITES:
        raise UnsafeSqlError("A write must start with INSERT, UPDATE, DELETE or MERGE.")
    if word in {"UPDATE", "DELETE"} and not _WHERE.search(sql):
        raise UnsafeSqlError(f"{word} without WHERE could change every row.")
