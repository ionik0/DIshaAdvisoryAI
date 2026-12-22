"""The Oracle adapter tells every borrowed connection which business it works for (VPD), and
never leaves the last caller's business on a pooled connection. No real database: the pool is
replaced by a stand-in."""

import pytest
from pydantic import SecretStr

from app.adapters.oracle import database as module
from app.core.config import Settings
from app.core.db import DbTarget

pytestmark = pytest.mark.anyio


class _Cursor:
    rowcount = 1
    description = [type("Column", (), {"name": "FOUND"})()]

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, sql, params, **kwargs):
        return None

    async def executemany(self, sql, rows):
        return None

    async def fetchone(self):
        return (1,)


class _Connection:
    def __init__(self, seen: list) -> None:
        self.seen = seen
        self.client_identifier = "left over from the last caller"

    def cursor(self):
        self.seen.append(self.client_identifier)  # what the statement would run with
        return _Cursor()

    async def commit(self):
        return None

    async def rollback(self):
        return None

    async def close(self):
        return None


class _Pool:
    def __init__(self, seen: list) -> None:
        self.seen = seen

    async def acquire(self):
        return _Connection(self.seen)


@pytest.fixture
def seen(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []
    monkeypatch.setattr(module.oracledb, "create_pool_async", lambda **kwargs: _Pool(calls))
    return calls


def _database() -> module.OracleDatabase:
    settings = Settings(_env_file=None, app_env="development")
    return module.OracleDatabase("write", DbTarget("h:1/kb", "KB_WRITE", SecretStr("p")), settings)


async def test_every_borrow_sets_the_business_or_clears_it(seen: list) -> None:
    db = _database()
    await db.fetch_one("SELECT 1 AS found FROM dual", {}, business_id="biz1")
    await db.fetch_one("SELECT 1 AS found FROM dual", {})
    await db.execute("UPDATE kb_chunks SET hidden_at = NULL WHERE business_id = :b", {"b": "biz2"},
                     business_id="biz2")
    await db.execute_batch([("DELETE FROM kb_chunks WHERE business_id = :b", [{"b": "biz3"}])],
                           business_id="biz3")
    assert seen == ["biz1", "", "biz2", "biz3"]


async def test_a_batch_reports_rows_changed_per_step(seen: list) -> None:
    changed = await _database().execute_batch([
        ("DELETE FROM kb_feedback WHERE business_id = :b", [{"b": "biz1"}]),
        ("DELETE FROM kb_chunks WHERE business_id = :b", []),
    ], business_id="biz1")
    assert changed == [1, 0]
