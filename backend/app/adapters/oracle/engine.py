"""Oracle connection pools: SQLAlchemy async engine + python-oracledb in thin mode.

Thin mode needs no Oracle Client install. This is the only module that loads the Oracle
driver; feature code reaches it through ``app.core.db`` (slice rule 2).
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from app.core.config import Settings

# create_async_engine picks oracledb's asyncio mode for either name (SQLAlchemy >= 2.0.25).
SUPPORTED_DRIVERS = ("oracle+oracledb", "oracle+oracledb_async")


def engine_options(settings: Settings) -> dict[str, Any]:
    """Pool settings: keep DB_POOL_MIN open, never more than DB_POOL_MAX (rule 16)."""
    return {
        "pool_size": settings.db_pool_min,
        "max_overflow": settings.db_pool_max - settings.db_pool_min,
        "pool_timeout": settings.db_pool_timeout_s,
        "pool_recycle": settings.db_pool_recycle_s,
        "pool_pre_ping": True,  # drop dead connections (idle timeouts, DB restarts)
    }


class OracleDatabase:
    """One logical database backed by an async SQLAlchemy engine."""

    def __init__(self, name: str, engine: AsyncEngine) -> None:
        self.name = name
        self.engine = engine

    def connect(self) -> AbstractAsyncContextManager[AsyncConnection]:
        """A pooled connection for reads."""
        return self.engine.connect()

    def transaction(self) -> AbstractAsyncContextManager[AsyncConnection]:
        """A pooled connection in a transaction (commit on success, rollback on error)."""
        return self.engine.begin()

    async def ping(self) -> None:
        """``SELECT 1 FROM DUAL``; raises if the database cannot be reached."""
        async with self.engine.connect() as conn:
            await conn.execute(text("SELECT 1 FROM DUAL"))

    async def close(self) -> None:
        """Close every pooled connection."""
        await self.engine.dispose()


def build(name: str, dsn: str, settings: Settings) -> OracleDatabase:
    """Create the pool for one logical database. No connection is opened until first use."""
    driver = make_url(dsn).drivername
    if driver not in SUPPORTED_DRIVERS:
        options = ", ".join(SUPPORTED_DRIVERS)
        raise ValueError(f"Database '{name}' URL must start with one of: {options}")
    engine = create_async_engine(dsn, **engine_options(settings))
    return OracleDatabase(name, engine)
