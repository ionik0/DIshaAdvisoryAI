"""adapters/oracle/engine.py: pool settings and URL checks. Never opens a connection."""

from __future__ import annotations

import asyncio

import pytest

from app.adapters.oracle.engine import OracleDatabase, build, engine_options
from app.core.config import Settings

URL = "oracle+oracledb://DISHA_ALPHA:secret-pw@alpha-host:1521/?service_name=FREEPDB1"


def make_settings(**overrides: object) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_engine_options_keep_pools_small() -> None:
    options = engine_options(make_settings())
    assert options["pool_size"] == 3
    assert options["max_overflow"] == 2  # 3 kept + 2 extra = 5 at most (rule 16)
    assert options["pool_pre_ping"] is True


def test_engine_options_follow_settings() -> None:
    options = engine_options(make_settings(db_pool_min=2, db_pool_max=4, db_pool_timeout_s=3))
    assert (options["pool_size"], options["max_overflow"], options["pool_timeout"]) == (2, 2, 3)


def test_build_creates_a_pool_without_connecting() -> None:
    db = build("alpha", URL, make_settings())
    try:
        assert isinstance(db, OracleDatabase)
        assert db.name == "alpha"
        assert db.engine.sync_engine.pool.size() == 3
        assert db.engine.dialect.name == "oracle"
        assert db.engine.dialect.is_async
        assert "secret-pw" not in repr(db.engine.url)
    finally:
        asyncio.run(db.close())


def test_build_rejects_a_non_oracle_url() -> None:
    with pytest.raises(ValueError, match="must start with"):
        build("alpha", "postgresql+asyncpg://u:p@h/db", make_settings())
