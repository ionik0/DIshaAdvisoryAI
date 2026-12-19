"""Hide, restore and delete with the fake database: one business only, all or nothing, logged
without personal data, and the business always passed to the database's privacy lock."""

import pytest

from app.adapters.fake.database import FakeDatabase
from app.features.privacy import service

pytestmark = pytest.mark.anyio


async def test_hide_marks_only_that_business_and_logs_it() -> None:
    db = FakeDatabase()
    db.answers.extend([{"passages": 4}, [4, 1]])
    result = await service.hide(db, "biz1")
    assert (result.action, result.passages) == ("hide", 4)
    update = next(c for c in db.calls if c.sql.lstrip().startswith("UPDATE"))
    assert "hidden_at = SYSTIMESTAMP" in update.sql and "business_id = :business_id" in update.sql
    assert update.params == [{"business_id": "biz1"}]
    assert db.saved["kb_ingest_log"] == [{"batch_id": "biz1", "action": "hide", "chunk_count": 4,
                                         "benchmark_count": 0, "actor": "dpdp job"}]


async def test_restore_clears_the_mark() -> None:
    db = FakeDatabase()
    db.answers.extend([{"passages": 4}, [4, 1]])
    result = await service.restore(db, "biz1")
    assert (result.action, result.passages) == ("restore", 4)
    update = next(c for c in db.calls if c.sql.lstrip().startswith("UPDATE"))
    assert "hidden_at = NULL" in update.sql and "hidden_at IS NOT NULL" in update.sql


async def test_delete_removes_feedback_and_passages_in_one_transaction() -> None:
    db = FakeDatabase()
    db.answers.extend([{"passages": 6, "feedback": 2}, [2, 6, 1]])
    result = await service.delete(db, "biz1")
    assert (result.action, result.passages, result.feedback) == ("delete", 6, 2)
    deletes = [c for c in db.calls if c.sql.startswith("DELETE")]
    assert [c.sql.split()[2] for c in deletes] == ["kb_feedback", "kb_chunks"]
    assert all(c.params == [{"business_id": "biz1"}] for c in deletes)
    assert all("WHERE business_id = :business_id" in c.sql for c in deletes)
    assert db.saved["kb_ingest_log"][0]["action"] == "delete"


async def test_a_failed_delete_saves_nothing() -> None:
    db = FakeDatabase()
    db.answers.extend([{"passages": 6, "feedback": 2}, RuntimeError("database lost")])
    with pytest.raises(RuntimeError):
        await service.delete(db, "biz1")
    assert "kb_chunks" not in db.saved and "kb_ingest_log" not in db.saved


@pytest.mark.parametrize("action", [service.hide, service.restore, service.delete])
async def test_every_statement_tells_the_database_which_business(action) -> None:
    db = FakeDatabase()
    await action(db, "biz1")
    assert db.calls and all(call.business_id == "biz1" for call in db.calls)
