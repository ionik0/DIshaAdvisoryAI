"""Optional checks against a real TEST database.

Skipped unless DB_TEST_DSN, DB_TEST_USER and DB_TEST_PASSWORD are set. CLAUDE.md Rule 0: the
user name must end in _TEST, or these tests refuse to run. They only read from DUAL and never
touch a table.
"""

import os
from decimal import Decimal

import pytest
from pydantic import SecretStr

from app.adapters.oracle.database import OracleDatabase
from app.core.config import Settings
from app.core.db import DbTarget

_DSN = os.environ.get("DB_TEST_DSN", "")
_USER = os.environ.get("DB_TEST_USER", "")
_PASSWORD = os.environ.get("DB_TEST_PASSWORD", "")

pytestmark = [
    pytest.mark.anyio,
    pytest.mark.skipif(not _DSN, reason="no test database: set DB_TEST_DSN, _USER, _PASSWORD"),
]


@pytest.fixture
async def db():
    if not _USER.upper().endswith("_TEST"):
        pytest.fail("Refusing to run: DB_TEST_USER must end in _TEST (CLAUDE.md Rule 0).")
    target = DbTarget(dsn=_DSN, user=_USER, password=SecretStr(_PASSWORD))
    database = OracleDatabase("test", target, Settings(_env_file=None))
    yield database
    await database.close()


async def test_fetch_one(db):
    assert await db.fetch_one("SELECT 1 AS one FROM dual", {}) == {"one": 1}


async def test_money_comes_back_as_decimal(db):
    row = await db.fetch_one("SELECT CAST(:amount AS NUMBER(15, 2)) AS amount FROM dual", {
        "amount": Decimal("2.35")
    })
    assert row == {"amount": Decimal("2.35")}


async def test_fetch_all_stops_at_the_limit(db):
    sql = "SELECT LEVEL AS n FROM dual CONNECT BY LEVEL <= 10 FETCH FIRST :limit ROWS ONLY"
    rows = await db.fetch_all(sql, {}, limit=3)
    assert [row["n"] for row in rows] == [1, 2, 3]
