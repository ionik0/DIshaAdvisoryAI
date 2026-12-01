"""Alembic environment for the Alpha DB (users, businesses, chat index, quotas, facts).

The URL comes from DB_ALPHA_DSN (env var or backend/.env), never from alembic.ini.
"""

from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import LogicalDB, dsn_for

VERSION_TABLE = "alembic_version_alpha"  # separate from the stage track's table
target_metadata = None  # set to the Alpha MetaData once the first tables exist


def _url() -> str:
    url = dsn_for(get_settings(), LogicalDB.ALPHA)
    if url is None:
        raise SystemExit("DB_ALPHA_DSN is not set; nothing to migrate.")
    return url


def run_offline() -> None:
    """``--sql`` mode: print the SQL instead of running it."""
    context.configure(
        url=_url(),
        target_metadata=target_metadata,
        version_table=VERSION_TABLE,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def _run(connection: Connection) -> None:
    context.configure(
        connection=connection, target_metadata=target_metadata, version_table=VERSION_TABLE
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    """Connect once (no pool) and run the migrations."""
    engine = create_async_engine(_url(), poolclass=pool.NullPool)
    try:
        async with engine.connect() as conn:
            await conn.run_sync(_run)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
