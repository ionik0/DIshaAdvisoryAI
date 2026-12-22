"""Alembic environment for the kb database. Migrations sign in as the owner role only.

With --sql Alembic prints the SQL instead of running it, so no connection is needed.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.core.db import configured_targets

if context.is_offline_mode():
    context.configure(
        url="oracle+oracledb://", literal_binds=True, dialect_opts={"paramstyle": "named"}
    )
else:
    settings = get_settings()
    target = configured_targets(settings).get("owner")
    if target is None:
        raise SystemExit("Set DB_KB_DSN, DB_KB_OWNER_USER and DB_KB_OWNER_PASSWORD first.")
    # The password goes in connect_args, never in a URL.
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
    context.configure(connection=engine.connect())

with context.begin_transaction():
    context.run_migrations()
