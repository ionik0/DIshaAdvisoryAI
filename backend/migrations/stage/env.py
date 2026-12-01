"""Alembic environment for the stage DBs (messages, verdicts, agent outputs, chat summaries).

All four stage DBs have the same schema (rule 14), so one set of migrations runs on each of
stage1..stage4 in turn. Pass ``-x db=stage2`` to migrate only one. When running on all four,
every DB_STAGEn_DSN must be set, so the schemas never drift apart.
"""

from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import STAGE_DBS, LogicalDB, dsn_for

VERSION_TABLE = "alembic_version_stage"  # separate from the alpha track's table
target_metadata = None  # set to the stage MetaData once the first tables exist


def _targets() -> list[tuple[LogicalDB, str]]:
    """The stage DBs to migrate, with their URLs. Fails if any chosen one is not configured."""
    chosen = context.get_x_argument(as_dictionary=True).get("db")
    if chosen:
        try:
            names = [LogicalDB(chosen)]
        except ValueError:
            raise SystemExit(f"-x db={chosen} is not a stage DB.") from None
        if names[0] not in STAGE_DBS:
            raise SystemExit(f"-x db={chosen} is not a stage DB.")
    else:
        names = list(STAGE_DBS)
    settings = get_settings()
    targets: list[tuple[LogicalDB, str]] = []
    for name in names:
        url = dsn_for(settings, name)
        if url is None:
            raise SystemExit(f"DB_{name.value.upper()}_DSN is not set; nothing was migrated.")
        targets.append((name, url))
    return targets


def run_offline() -> None:
    """``--sql`` mode: print the SQL once (it is the same for every stage DB)."""
    _, url = _targets()[0]
    context.configure(
        url=url,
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
    """Migrate each chosen stage DB one after another, stopping at the first failure."""
    for name, url in _targets():
        print(f"Migrating {name.value} ...")
        engine = create_async_engine(url, poolclass=pool.NullPool)
        try:
            async with engine.connect() as conn:
                await conn.run_sync(_run)
        finally:
            await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    asyncio.run(run_online())
