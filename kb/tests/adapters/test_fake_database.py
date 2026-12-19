"""The fake applies the same SQL rules as the real adapter, so tests catch unsafe SQL."""

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import UnsafeSqlError


@pytest.mark.anyio
async def test_fake_records_calls_and_answers() -> None:
    db = FakeDatabase()
    db.answers.append({"chunk_id": "c1"})
    row = await db.fetch_one("SELECT chunk_id FROM kb_chunks WHERE chunk_id = :id", {"id": "c1"})
    assert row == {"chunk_id": "c1"}
    assert db.calls[0].params == {"id": "c1"}


@pytest.mark.anyio
async def test_fake_refuses_unsafe_sql() -> None:
    with pytest.raises(UnsafeSqlError):
        await FakeDatabase().execute("DELETE FROM kb_chunks", {})
