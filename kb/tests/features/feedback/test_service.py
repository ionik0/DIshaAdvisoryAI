"""Feedback with the fake database: one business only, one answer per passage, counts only for
shared passages, notes cleaned, all or nothing."""

import datetime as dt

import pytest

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.documents import FakeRedactor
from app.features.feedback import service
from app.features.feedback.models import FeedbackRequest

pytestmark = pytest.mark.anyio

SHARED = "0b6f4c1e-7d2a-4f3b-9c8d-1a2b3c4d5e6f"
OWN = "1c7a5d2f-8e3b-4a4c-8d9e-2b3c4d5e6f70"


def request(**change) -> FeedbackRequest:
    body = {"business_id": "biz1", "chunk_ids": [SHARED], "verdict": "wrong", **change}
    return FeedbackRequest(**body)


def found(chunk_id: str = SHARED, owner: str | None = None,
          previous: str | None = None) -> dict:
    return {"chunk_id": chunk_id, "owner": owner, "previous": previous}


async def test_a_first_answer_is_saved_and_counted() -> None:
    db = FakeDatabase()
    db.answers.append([found()])
    result = await service.record(db, None, request())
    assert result.saved == 1
    [saved] = db.saved["kb_feedback"]
    assert {k: saved[k] for k in ("business_id", "chunk_id", "verdict", "note")} == {
        "business_id": "biz1", "chunk_id": SHARED, "verdict": "wrong", "note": None}
    assert db.saved["kb_feedback_totals"] == [{"chunk_id": SHARED, "helpful": 0, "wrong": 1}]


async def test_a_changed_answer_moves_the_count() -> None:
    db = FakeDatabase()
    db.answers.append([found(previous="helpful")])
    await service.record(db, None, request(verdict="wrong"))
    assert db.saved["kb_feedback_totals"] == [{"chunk_id": SHARED, "helpful": -1, "wrong": 1}]


async def test_the_same_answer_again_is_not_counted_twice() -> None:
    db = FakeDatabase()
    db.answers.append([found(previous="wrong")])
    result = await service.record(db, None, request(verdict="wrong"))
    assert result.saved == 1  # the row is still saved (its note may have changed)
    assert db.saved.get("kb_feedback_totals", []) == []


async def test_feedback_on_a_founders_own_file_is_never_counted() -> None:
    db = FakeDatabase()
    db.answers.append([found(), found(OWN, owner="biz1")])
    result = await service.record(db, None, request(chunk_ids=[SHARED, OWN]))
    assert result.saved == 2
    assert [r["chunk_id"] for r in db.saved["kb_feedback_totals"]] == [SHARED]


async def test_an_unknown_or_other_business_passage_saves_nothing() -> None:
    db = FakeDatabase()
    db.answers.append([found()])  # OWN was not found: missing, hidden or another business's
    with pytest.raises(service.PassageNotFoundError):
        await service.record(db, None, request(chunk_ids=[SHARED, OWN]))
    assert db.saved == {}


async def test_the_note_is_cleaned_before_it_is_stored() -> None:
    db = FakeDatabase()
    db.answers.append([found()])
    await service.record(db, FakeRedactor(), request(note="Wrong, ask me at a@b.in"))
    assert db.saved["kb_feedback"][0]["note"] == "Wrong, ask me at [EMAIL]"


async def test_a_failed_save_saves_nothing() -> None:
    db = FakeDatabase()
    db.answers.extend([[found()], RuntimeError("database down")])
    with pytest.raises(RuntimeError):
        await service.record(db, None, request())
    assert db.saved == {}


async def test_every_statement_names_the_business_and_uses_fixed_sql() -> None:
    db = FakeDatabase()
    db.answers.append([found()])
    await service.record(db, None, request())
    lookup, save, count = db.calls
    assert all(c.business_id == "biz1" for c in db.calls)  # the privacy lock is told
    assert lookup.params["business_id"] == "biz1" and lookup.params["c1"] is None
    assert ":c9" in lookup.sql and "hidden_at IS NULL" in lookup.sql
    assert "f.business_id = s.business_id" in save.sql


async def test_the_summary_lists_counts_only() -> None:
    db = FakeDatabase()
    at = dt.datetime(2026, 12, 20, 10, 0)
    db.answers.append([{"chunk_id": SHARED, "source_id": "disha-playbooks", "title": "GST basics",
                        "helpful": 2, "wrong": 7, "updated_at": at}])
    result = await service.summary(db)
    assert result.passages[0].wrong == 7
    [call] = db.calls
    assert call.business_id is None and "c.business_id IS NULL" in call.sql
    assert "c.status = 'approved'" in call.sql
    assert "note" not in call.sql and "kb_feedback " not in call.sql


async def test_a_note_in_another_language_gets_a_message_about_notes() -> None:
    from app.core.ports import DocumentError, PiiRedactor, Redacted

    class Refuses(PiiRedactor):
        def redact(self, text, keep=()) -> Redacted:
            raise DocumentError("Right now only English and Hinglish files can be read.")

    db = FakeDatabase()
    with pytest.raises(DocumentError, match="notes can be written in English or Hinglish"):
        await service.record(db, Refuses(), request(note="une autre langue"))
    assert db.calls == []  # nothing looked up or saved
