"""Databases by logical name. Nothing else in the app knows hosts, accounts or VMs (rule 12).

Usage in a repository::

    from app.core.db import LogicalDB, get_db

    async with get_db(LogicalDB.ALPHA).transaction() as conn:
        await conn.execute(...)   # SQLAlchemy Core; always filter client data by business_id

Each logical name reads its own env var (``DB_ALPHA_DSN``, ``DB_STAGE1_DSN``, ...). Pools are
created on first use and closed on shutdown. Moving a database to another server means changing
its env var only. ``kb`` is not here: the backend reaches the KB through the kb/ service over HTTP.
"""

from __future__ import annotations

import asyncio
import importlib
from collections.abc import Callable
from enum import StrEnum
from functools import lru_cache

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.core.ports import Database

log = get_logger(__name__)


class LogicalDB(StrEnum):
    """Every database the backend talks to directly (docs/ARCHITECTURE.md, Logical databases)."""

    ALPHA = "alpha"
    STAGE1 = "stage1"
    STAGE2 = "stage2"
    STAGE3 = "stage3"
    STAGE4 = "stage4"
    MAINT = "maint"


STAGE_DBS: tuple[LogicalDB, ...] = (
    LogicalDB.STAGE1,
    LogicalDB.STAGE2,
    LogicalDB.STAGE3,
    LogicalDB.STAGE4,
)

# Config name -> "module:build". Modules are imported only when chosen.
ADAPTERS: dict[str, str] = {
    "oracle": "app.adapters.oracle.engine:build",
    "fake": "app.adapters.fake.db:build",
}

TEST_SUFFIX = "_TEST"


class DatabaseNotConfiguredError(RuntimeError):
    """The env var for this logical database is empty."""


class NotATestDatabaseError(RuntimeError):
    """A test or reset script was pointed at a database that is not clearly a test one (Rule 0)."""


def _logical(name: str | LogicalDB) -> LogicalDB:
    try:
        return LogicalDB(name)
    except ValueError:
        options = ", ".join(db.value for db in LogicalDB)
        raise ValueError(f"Unknown database '{name}'. Options: {options}") from None


def dsn_for(settings: Settings, name: str | LogicalDB) -> str | None:
    """The connection URL for ``name`` from its env var, or None when not set."""
    secret = getattr(settings, f"db_{_logical(name).value}_dsn")
    value = secret.get_secret_value().strip() if secret else ""
    return value or None


def _builder(adapter: str) -> Callable[[str, str, Settings], Database]:
    try:
        target = ADAPTERS[adapter]
    except KeyError:
        options = ", ".join(sorted(ADAPTERS))
        raise ValueError(f"Unknown DB_ADAPTER '{adapter}'. Options: {options}") from None
    module_name, attr = target.split(":")
    return getattr(importlib.import_module(module_name), attr)


class DatabaseRegistry:
    """Holds one pool per logical database, created on first use."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._dbs: dict[LogicalDB, Database] = {}

    def is_configured(self, name: str | LogicalDB) -> bool:
        """True if the env var for ``name`` is set."""
        return dsn_for(self.settings, name) is not None

    def get(self, name: str | LogicalDB) -> Database:
        """The database for ``name``. Raises ``DatabaseNotConfiguredError`` if its URL is empty."""
        logical = _logical(name)
        if logical not in self._dbs:
            dsn = dsn_for(self.settings, logical)
            if dsn is None:
                env = f"DB_{logical.value.upper()}_DSN"
                msg = f"Database '{logical}' is not configured: set {env}."
                raise DatabaseNotConfiguredError(msg)
            build = _builder(self.settings.db_adapter)
            self._dbs[logical] = build(logical.value, dsn, self.settings)
            log.info("database pool created", extra={"db": logical.value})
        return self._dbs[logical]

    async def _status(self, logical: LogicalDB) -> str:
        if not self.is_configured(logical):
            return "not_configured"
        try:
            await asyncio.wait_for(self.get(logical).ping(), self.settings.db_health_timeout_s)
        except Exception as exc:  # any failure means "down"; details stay in the log
            # Only the error type is logged: messages can include connection details.
            log.warning("database ping failed", extra={"db": logical.value,
                                                        "error": type(exc).__name__})
            return "down"
        return "ok"

    async def check_all(self) -> dict[str, str]:
        """``ok``, ``down`` or ``not_configured`` for every logical database. Never shows hosts."""
        names = list(LogicalDB)
        results = await asyncio.gather(*(self._status(n) for n in names))
        return {n.value: status for n, status in zip(names, results, strict=True)}

    async def close_all(self) -> None:
        """Close every pool that was opened. Safe to call more than once."""
        dbs, self._dbs = self._dbs, {}
        for logical, db in dbs.items():
            try:
                await db.close()
            except Exception as exc:
                log.warning("database close failed", extra={"db": logical.value,
                                                             "error": type(exc).__name__})


@lru_cache
def get_registry() -> DatabaseRegistry:
    """The process-wide registry (a FastAPI dependency; tests override it)."""
    return DatabaseRegistry(get_settings())


def get_db(name: str | LogicalDB) -> Database:
    """Shortcut: ``get_registry().get(name)``."""
    return get_registry().get(name)


def assert_test_dsn(dsn: str, settings: Settings | None = None) -> None:
    """Refuse unless ``dsn`` clearly points at a test schema (CLAUDE.md Rule 0, fail closed).

    Every test or reset script that writes to a real Oracle database must call this first.
    The schema (the user in the URL) must end in ``_TEST``, and the URL must not be one of the
    configured real databases.
    """
    try:
        url = make_url(dsn)
    except ArgumentError:
        raise NotATestDatabaseError("Not a valid database URL; refusing.") from None
    schema = (url.username or "").upper()
    if not schema.endswith(TEST_SUFFIX):
        shown = schema or "(none)"
        raise NotATestDatabaseError(
            f"Schema '{shown}' does not end in {TEST_SUFFIX}; refusing to run against it."
        )
    settings = settings or get_settings()
    for logical in LogicalDB:
        if dsn_for(settings, logical) == dsn:
            raise NotATestDatabaseError(
                f"This URL is the configured '{logical}' database; refusing to run against it."
            )
