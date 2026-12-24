"""Privacy with the KB and the deletion records (feature 2). Fakes only, no real database or KB.

The KB follows Alpha: hidden at the founder's delete, shown again on a restore, deleted by the
job. The job records each removal in the Maint DB first, and "reapply" uses those records after
a backup is restored. CLAUDE.md Rule 0: nothing here touches real data.
"""

from datetime import timedelta

import pytest

from app.core.db import Databases
from app.core.ports import KnowledgeBaseError
from app.features.privacy import service
from app.features.privacy.models import (
    DeleteAccountInput,
    DeleteBusinessInput,
    PurgeRefusedError,
)
from tests.features.privacy.test_service import (
    BID,
    BID2,
    BUSINESS_ROW,
    CUTOFF,
    LONG_AGO,
    ME,
    NOW,
    RECENTLY,
    World,
)

pytestmark = pytest.mark.anyio

DUE = CUTOFF - timedelta(days=1)  # what reapply sets: past the grace period


@pytest.fixture
def world() -> World:
    return World()


def _queue_business_purge(world):
    """Answers for removing one business: still due, its sessions DBs, then row counts."""
    world.alpha.answers.extend([
        {"business_id": BID},  # still due
        [{"messages_db": "sessions"}],
        2, 3, 5, 2, 1, 1,  # model_usage, business_facts, documents, call_requests, chats,
        # businesses
    ])
    world.sessions_db.answers.extend([4, 2, 6])  # agent_outputs, verdicts, messages


def _deletes(world) -> list:
    return [c for db in (world.alpha, world.sessions_db) for c in db.calls
            if c.sql.startswith("DELETE")]


# --- the founder deletes: the KB hides the files ----------------------------------------------


async def test_deleting_a_business_hides_it_in_the_kb(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    await service.delete_business(
        world.databases, ME, BID, DeleteBusinessInput(confirm_name="Kulhad Co."),
        kb=world.kb, now=NOW,
    )
    assert world.kb.privacy_calls == [("hide", BID)]


async def test_a_kb_that_does_not_answer_does_not_undo_the_founders_delete(world, caplog):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    world.kb.privacy_answers.append(KnowledgeBaseError("kb unreachable"))

    out = await service.delete_business(
        world.databases, ME, BID, DeleteBusinessInput(confirm_name="Kulhad Co."),
        kb=world.kb, now=NOW,
    )

    assert out.message.startswith("The business is deleted")
    assert "kb did not hide" in caplog.text
    assert BID not in caplog.text  # IDs stay out of the log


async def test_a_bug_in_the_kb_call_is_not_hidden(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    world.kb.privacy_answers.append(ValueError("a bug"))
    with pytest.raises(ValueError):
        await service.delete_business(
            world.databases, ME, BID, DeleteBusinessInput(confirm_name="Kulhad Co."),
            kb=world.kb, now=NOW,
        )


async def test_without_the_kb_the_delete_still_works(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    await service.delete_business(
        world.databases, ME, BID, DeleteBusinessInput(confirm_name="Kulhad Co."),
        kb=None, now=NOW,
    )
    assert world.kb.privacy_calls == []


async def test_deleting_an_account_hides_every_business_in_the_kb(world):
    world.alpha.answers.extend([
        {"user_id": "user_abc", "created_at": NOW},  # get_me
        [],  # no autopay running
        1, 1,  # businesses, then the account, marked deleted
        [{"business_id": BID, "deleted_at": NOW}, {"business_id": BID2, "deleted_at": NOW}],
    ])
    world.kb.privacy_answers.extend([KnowledgeBaseError("kb 500"), 3])  # one fails: logged only

    await service.delete_account(
        world.databases, None, ME, DeleteAccountInput(confirm="DELETE"), kb=world.kb, now=NOW
    )

    assert sorted(world.kb.privacy_calls) == [("hide", BID), ("hide", BID2)]
    assert world.alpha.calls[-1].params["user_id"] == "user_abc"  # only this founder's


# --- Disha restores: the KB first, and nothing changes if it fails ----------------------------


def _alone(deleted_at):
    """A deleted business whose owner's account is not deleted."""
    return {"user_id": "user_abc", "deleted_at": deleted_at, "owner_deleted_at": None}


async def test_restore_asks_the_kb_before_alpha(world):
    world.alpha.answers.extend([_alone(RECENTLY), 1])
    result = await service.restore_business(
        world.databases, BID, kb=world.kb, kb_required=True, now=NOW
    )
    assert result.restored and result.message == "Restored."
    assert world.kb.privacy_calls == [("restore", BID)]


async def test_restore_stops_when_the_kb_does_not_answer(world):
    world.alpha.answers.append(_alone(RECENTLY))
    world.kb.privacy_answers.append(KnowledgeBaseError("kb unreachable"))
    result = await service.restore_business(
        world.databases, BID, kb=world.kb, kb_required=True, now=NOW
    )
    assert not result.restored and "nothing changed" in result.message
    assert not any(c.sql.startswith("UPDATE") for c in world.alpha.calls)


async def test_restore_refuses_without_the_kb_in_production(world):
    world.alpha.answers.append(_alone(RECENTLY))
    result = await service.restore_business(
        world.databases, BID, kb=None, kb_required=True, now=NOW
    )
    assert not result.restored and "Nothing changed" in result.message
    assert not any(c.sql.startswith("UPDATE") for c in world.alpha.calls)


async def test_restore_without_the_kb_in_development_says_so(world):
    world.alpha.answers.extend([_alone(RECENTLY), 1])
    result = await service.restore_business(
        world.databases, BID, kb=None, kb_required=False, now=NOW
    )
    assert result.restored and result.message.startswith("Restored.")
    assert "not asked" in result.message


async def test_restore_too_late_does_not_ask_the_kb(world):
    world.alpha.answers.append(_alone(LONG_AGO))
    result = await service.restore_business(
        world.databases, BID, kb=world.kb, kb_required=True, now=NOW
    )
    assert "Too late" in result.message and world.kb.privacy_calls == []


async def test_grace_period_ending_during_the_restore_hides_it_again(world):
    world.alpha.answers.extend([_alone(RECENTLY), 0])
    result = await service.restore_business(
        world.databases, BID, kb=world.kb, kb_required=True, now=NOW
    )
    assert not result.restored and "Too late" in result.message
    assert world.kb.privacy_calls == [("restore", BID), ("hide", BID)]


async def test_restore_account_stops_when_the_kb_fails_for_one_business(world):
    world.alpha.answers.extend([
        {"deleted_at": RECENTLY}, [{"business_id": BID}, {"business_id": BID2}],
    ])
    world.kb.privacy_answers.extend([1, KnowledgeBaseError("kb 500")])
    result = await service.restore_account(
        world.databases, "user_abc", kb=world.kb, kb_required=True, now=NOW
    )
    assert not result.restored and "nothing changed" in result.message
    assert not any(c.sql.startswith("UPDATE") for c in world.alpha.calls)


# --- the job: refuses without what it needs ---------------------------------------------------


async def test_the_job_refuses_to_remove_without_the_maint_db(world):
    databases = Databases({"alpha": world.alpha, "sessions": world.sessions_db})
    with pytest.raises(PurgeRefusedError, match="Maint DB"):
        await service.purge(databases, world.accounts, apply=True, **world.with_kb, now=NOW)
    assert world.alpha.calls == []  # it stops before reading anything


async def test_the_job_refuses_to_remove_without_the_kb_in_production(world):
    with pytest.raises(PurgeRefusedError, match="KB"):
        await service.purge(
            world.databases, world.accounts, apply=True, kb=None, kb_required=True, now=NOW
        )
    assert world.alpha.calls == []


async def test_without_the_kb_in_development_the_job_runs_and_warns(world, caplog):
    world.alpha.answers.append([{"business_id": BID}])
    _queue_business_purge(world)
    world.alpha.answers.append([])
    report = await service.purge(
        world.databases, world.accounts, apply=True, kb=None, kb_required=False, now=NOW
    )
    assert report.businesses == 1
    assert "development only" in caplog.text


async def test_a_dry_run_needs_neither_the_maint_db_nor_the_kb(world):
    databases = Databases({"alpha": world.alpha})
    world.alpha.answers.extend([[{"business_id": BID}], []])
    report = await service.purge(
        databases, world.accounts, apply=False, kb=None, kb_required=True, now=NOW
    )
    assert report.businesses == 1
    assert world.kb.privacy_calls == [] and world.maint.calls == []


# --- the job: record, then the KB, then our own rows ------------------------------------------


async def test_a_business_is_recorded_then_deleted_in_the_kb_then_here(world):
    world.alpha.answers.append([{"business_id": BID}])
    _queue_business_purge(world)
    world.alpha.answers.append([])

    report = await service.purge(
        world.databases, world.accounts, apply=True, **world.with_kb, now=NOW
    )

    assert report.businesses == 1
    [record] = world.maint.calls
    assert record.sql.startswith("MERGE INTO deletion_records")
    assert "WHEN NOT MATCHED THEN INSERT" in record.sql  # a second save keeps the first date
    assert record.params == {"subject_id": BID, "kind": "business", "removed_at": NOW}
    assert world.kb.privacy_calls == [("delete", BID)]
    assert len(_deletes(world)) == 9  # 3 in the sessions DB, 6 in Alpha


async def test_when_the_kb_fails_the_business_waits_with_everything_in_place(world):
    world.alpha.answers.extend([[{"business_id": BID}], {"business_id": BID}, []])
    world.kb.privacy_answers.append(KnowledgeBaseError("kb 500"))

    report = await service.purge(
        world.databases, world.accounts, apply=True, **world.with_kb, now=NOW
    )

    assert (report.businesses, report.businesses_waiting) == (0, 1)
    assert _deletes(world) == []  # the business row stays: the next run tries again
    assert len(world.maint.calls) == 1  # already remembered, so a restore can't lose it


async def test_when_the_record_cant_be_saved_nothing_is_deleted(world):
    world.alpha.answers.extend([[{"business_id": BID}], {"business_id": BID}])
    world.maint.answers.append(RuntimeError("maint unreachable"))
    with pytest.raises(RuntimeError):
        await service.purge(world.databases, world.accounts, apply=True, **world.with_kb, now=NOW)
    assert world.kb.privacy_calls == [] and _deletes(world) == []


async def test_an_account_is_recorded_after_its_businesses(world):
    world.alpha.answers.extend([
        [],  # no businesses due on their own
        [{"user_id": "user_old"}],
        [{"business_id": BID, "deleted_at": LONG_AGO}],
    ])
    _queue_business_purge(world)
    world.alpha.answers.extend([0, 1, 0, 0, 1])  # account rows, unlinking, users

    report = await service.purge(
        world.databases, world.accounts, apply=True, **world.with_kb, now=NOW
    )

    assert report.accounts == 1
    assert [c.params["subject_id"] for c in world.maint.calls] == [BID, "user_old"]
    assert world.maint.calls[1].params["kind"] == "account"


async def test_an_account_waits_when_the_kb_keeps_one_of_its_businesses(world):
    world.alpha.answers.extend([
        [], [{"user_id": "user_old"}], [{"business_id": BID, "deleted_at": LONG_AGO}],
        {"business_id": BID},  # the business is still due
    ])
    world.kb.privacy_answers.append(KnowledgeBaseError("kb 500"))

    report = await service.purge(
        world.databases, world.accounts, apply=True, **world.with_kb, now=NOW
    )

    assert (report.accounts, report.accounts_waiting) == (0, 1)
    assert _deletes(world) == [] and world.accounts.deleted == []


# --- reapply, after a backup is restored ------------------------------------------------------


RECORDS = [
    {"subject_id": BID, "kind": "business"},  # came back with the restore
    {"subject_id": BID2, "kind": "business"},  # did not
    {"subject_id": "user_old", "kind": "account"},  # came back
]


async def test_reapply_dry_run_counts_and_changes_nothing(world):
    world.maint.answers.append(RECORDS)
    world.alpha.answers.extend([{"business_id": BID}, None, {"user_id": "user_old"}])

    report = await service.reapply(world.databases, apply=False, **world.with_kb, now=NOW)

    assert (report.records, report.businesses_back, report.accounts_back) == (3, 1, 1)
    assert not any(c.method == "execute" for c in world.alpha.calls)
    assert world.kb.privacy_calls == []


async def test_reapply_marks_what_came_back_and_deletes_kb_files_again(world):
    world.maint.answers.append(RECORDS)
    world.alpha.answers.extend([
        {"business_id": BID}, 1,  # present, marked due
        None,  # not present
        {"user_id": "user_old"}, 1,  # present, marked due
    ])
    world.kb.privacy_answers.extend([2, KnowledgeBaseError("kb 500")])

    report = await service.reapply(world.databases, apply=True, **world.with_kb, now=NOW)

    assert (report.businesses_back, report.accounts_back) == (1, 1)
    # The KB is asked about every recorded business: a KB backup may hold either one.
    assert world.kb.privacy_calls == [("delete", BID), ("delete", BID2)]
    assert (report.kb_deleted, report.kb_failed) == (1, 1)
    marks = [c for c in world.alpha.calls if c.method == "execute"]
    assert marks[0].sql.startswith("UPDATE businesses SET deleted_at = :due")
    assert "WHERE business_id = :business_id AND" in marks[0].sql  # one business only (Rule 0)
    assert marks[0].params == {"business_id": BID, "due": DUE, "now": NOW}
    assert marks[1].sql.startswith("UPDATE users SET deleted_at = :due")
    assert marks[1].params == {"user_id": "user_old", "due": DUE}
    # It never deletes anything itself: the next "run --apply" does, with the reviewed SQL.
    assert _deletes(world) == []


async def test_reapply_reads_every_page_of_records(world, monkeypatch):
    monkeypatch.setattr(service, "REAPPLY_PAGE", 2)
    world.maint.answers.extend([RECORDS[:2], RECORDS[2:]])
    await service.reapply(world.databases, apply=False, **world.with_kb, now=NOW)
    pages = [c for c in world.maint.calls if c.method == "fetch_all"]
    assert [p.params["after"] for p in pages] == ["!", BID2]  # the second starts after the first
    assert all(p.params["limit"] == 2 for p in pages)


async def test_reapply_needs_the_maint_db(world):
    databases = Databases({"alpha": world.alpha})
    with pytest.raises(PurgeRefusedError, match="Maint DB"):
        await service.reapply(databases, apply=False, **world.with_kb, now=NOW)


async def test_reapply_needs_the_kb_in_production(world):
    with pytest.raises(PurgeRefusedError, match="KB"):
        await service.reapply(world.databases, apply=True, kb=None, kb_required=True, now=NOW)
    assert world.maint.calls == []


async def test_reapply_stops_on_an_unknown_kind(world):
    world.maint.answers.append([{"subject_id": BID, "kind": "something"}])
    with pytest.raises(RuntimeError):
        await service.reapply(world.databases, apply=True, **world.with_kb, now=NOW)


async def test_reapply_logs_counts_only(world, caplog):
    caplog.set_level("INFO")
    world.maint.answers.append(RECORDS)
    await service.reapply(world.databases, apply=True, **world.with_kb, now=NOW)
    assert "reapply done" in caplog.text
    assert BID not in caplog.text and "user_old" not in caplog.text
