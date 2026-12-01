"""The fake database keeps the same rules as the real one, so tests catch unsafe SQL."""

import pytest

from app.adapters.fake.database import Call, FakeDatabase
from app.core.db import DatabaseUnavailableError, UnsafeSqlError

pytestmark = pytest.mark.anyio

LIST = "SELECT chat_id FROM chats WHERE business_id = :b FETCH FIRST :limit ROWS ONLY"


async def test_answers_in_order_and_records_calls():
    db = FakeDatabase()
    db.answers.extend([{"user_id": "u1"}, [{"chat_id": "c1"}], 3])

    assert await db.fetch_one("SELECT user_id FROM users WHERE user_id = :id", {"id": "u1"}) == {
        "user_id": "u1"
    }
    assert await db.fetch_all(LIST, {"b": "b1"}, limit=20) == [{"chat_id": "c1"}]
    assert await db.execute("DELETE FROM chats WHERE business_id = :b", {"b": "b1"}) == 3
    assert [c.method for c in db.calls] == ["fetch_one", "fetch_all", "execute"]
    assert db.calls[1] == Call("fetch_all", LIST, {"b": "b1", "limit": 20})


async def test_defaults_when_nothing_is_queued():
    db = FakeDatabase()
    assert await db.fetch_one("SELECT 1 FROM dual", {}) is None
    assert await db.fetch_all(LIST, {"b": "b1"}, limit=5) == []
    assert await db.execute("INSERT INTO t (a) VALUES (:a)", {"a": 1}) == 1
    rows = [{"a": 1}, {"a": 2}]
    assert await db.execute_many("INSERT INTO t (a) VALUES (:a)", rows) == 2
    assert db.calls[-1].params == rows


async def test_queued_exception_is_raised():
    db = FakeDatabase()
    db.answers.append(DatabaseUnavailableError("alpha", "DPY-6005"))
    with pytest.raises(DatabaseUnavailableError):
        await db.fetch_one("SELECT 1 FROM dual", {})


async def test_unsafe_sql_is_refused_before_it_is_recorded():
    db = FakeDatabase()
    with pytest.raises(UnsafeSqlError):
        await db.execute("DROP TABLE users", {})
    with pytest.raises(UnsafeSqlError):
        await db.execute_many("UPDATE users SET plan = :p", [{"p": "x"}])
    with pytest.raises(UnsafeSqlError):
        await db.fetch_all("SELECT * FROM users", {}, limit=10)
    assert db.calls == []


async def test_close():
    db = FakeDatabase()
    await db.close()
    assert db.closed
