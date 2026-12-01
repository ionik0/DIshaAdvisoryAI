"""Alembic environment for the Alpha database.

The connection settings come from DB_ALPHA_DSN, DB_ALPHA_USER and DB_ALPHA_PASSWORD through
app/core/db.py, never from alembic.ini. With --sql, Alembic prints the SQL instead of running
it, so no connection is needed.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.core.db import configured_targets
from app.core.logging import configure_logging

DB_NAME = "alpha"

settings = get_settings()
configure_logging(settings.log_level, json_lines=settings.is_production)


def run_offline() -> None:
    """--sql: write Oracle SQL to the screen without connecting."""
    context.configure(
        url="oracle+oracledb://",
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    """Connect to Alpha and apply the migrations it doesn't have yet."""
    target = configured_targets(settings).get(DB_NAME)
    if target is None:
        raise SystemExit("Set DB_ALPHA_DSN, DB_ALPHA_USER and DB_ALPHA_PASSWORD first.")
    # The password goes in connect_args, never in a URL (CLAUDE.md rule 27).
    engine = create_engine(
        "oracle+oracledb://",
        connect_args={
            "user": target.user,
            "password": target.password.get_secret_value(),
            "dsn": target.dsn,
            "tcp_connect_timeout": settings.db_timeout_s,
        },
        poolclass=pool.NullPool,
    )
    with engine.connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_offline()
else:
    run_online()
