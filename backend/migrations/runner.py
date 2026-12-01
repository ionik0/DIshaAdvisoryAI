"""Shared Alembic runner for every database group (alpha, and stage1-stage4).

Each env.py calls run_migrations() with the logical database name. Connection settings come
from DB_<NAME>_DSN, _USER and _PASSWORD through app/core/db.py, never from alembic.ini. With
--sql, Alembic prints the SQL instead of running it, so no connection is needed.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.core.db import configured_targets
from app.core.logging import configure_logging


def run_migrations(db_name: str) -> None:
    """Apply (or, with --sql, print) the migrations for one logical database."""
    settings = get_settings()
    configure_logging(settings.log_level, json_lines=settings.is_production)
    if context.is_offline_mode():
        _offline()
    else:
        _online(db_name)


def _offline() -> None:
    context.configure(
        url="oracle+oracledb://",
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def _online(db_name: str) -> None:
    settings = get_settings()
    target = configured_targets(settings).get(db_name)  # type: ignore[call-overload]
    if target is None:
        env = f"DB_{db_name.upper()}"
        raise SystemExit(f"Set {env}_DSN, {env}_USER and {env}_PASSWORD first.")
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
