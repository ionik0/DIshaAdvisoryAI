"""Privacy: deleting a business or an account, restoring, and the deletion job (with fakes)."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from app.adapters.fake.accounts import FakeAccountDirectory
from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.knowledge import FakeKnowledgeBase
from app.adapters.fake.payments import FakePaymentGateway
from app.core.db import Databases
from app.core.ports import AccountDirectoryError, PaymentError
from app.core.security import ApiError
from app.features.privacy import service
from app.features.privacy.models import DeleteAccountInput, DeleteBusinessInput
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
NOW = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
CUTOFF = NOW - timedelta(days=30)
LONG_AGO = NOW - timedelta(days=31)  # past the grace period
RECENTLY = NOW - timedelta(days=5)  # still inside it
BID, BID2 = "b" * 32, "d" * 32
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": None,
    "users_count": None, "paying_users": None, "created_at": NOW,
}


class World:
    def __init__(self):
        self.alpha = FakeDatabase()
        self.sessions_db = FakeDatabase()
        self.maint = FakeDatabase()
        self.accounts = FakeAccountDirectory()
        self.kb = FakeKnowledgeBase()
        self.databases = Databases(
            {"alpha": self.alpha, "sessions": self.sessions_db, "maint": self.maint}
        )
        # What the command line passes in production: the KB, and the rule that it is needed.
        self.with_kb = {"kb": self.kb, "kb_required": True}

    def statements(self, db: FakeDatabase, start: str) -> list:
        return [c for c in db.calls if c.sql.startswith(start)]

    def deletes(self, db: FakeDatabase) -> list[str]:
        """The table of every DELETE, in order."""
        return [c.sql.split()[2] for c in db.calls if c.sql.startswith("DELETE")]


@pytest.fixture
def world() -> World:
    return World()


# --- delete a business ------------------------------------------------------------------------


async def test_delete_business_hides_it_and_says_when_it_goes(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])

    out = await service.delete_business(
        world.databases, ME, BID, DeleteBusinessInput(confirm_name="Kulhad Co."),
            kb=world.kb, now=NOW,
    )

    assert out.deletes_on == date(2027, 1, 20)
    assert "2027-01-20" in out.message
    update = world.alpha.calls[1]
    assert update.sql.startswith("UPDATE businesses SET deleted_at = :now")
    # Only this business, only if it is the founder's and not already deleted (rule 9, Rule 0).
    assert "business_id = :business_id AND user_id = :user_id AND deleted_at IS NULL" in update.sql
    assert update.params == {"business_id": BID, "user_id": "user_abc", "now": NOW}
    assert world.deletes(world.alpha) == []  # nothing removed now


async def test_the_typed_name_must_match(world):
    world.alpha.answers.append(BUSINESS_ROW)
    with pytest.raises(ApiError) as caught:
        await service.delete_business(
            world.databases, ME, BID, DeleteBusinessInput(confirm_name="kulhad co"),
            kb=world.kb, now=NOW,
        )
    assert (caught.value.status, caught.value.code) == (422, "confirm_mismatch")
    assert len(world.alpha.calls) == 1  # no UPDATE


async def test_spaces_around_the_name_are_ignored(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1])
    await service.delete_business(
        world.databases, ME, BID, DeleteBusinessInput(confirm_name="  Kulhad Co. "),
        kb=world.kb, now=NOW,
    )


async def test_someone_elses_business_is_404(world):
    world.alpha.answers.append(None)
    with pytest.raises(ApiError) as caught:
        await service.delete_business(
            world.databases, ME, BID, DeleteBusinessInput(confirm_name="Kulhad Co."),
            kb=world.kb, now=NOW,
        )
    assert caught.value.status == 404
    assert len(world.alpha.calls) == 1


async def test_deleted_a_moment_ago_is_404(world):
    world.alpha.answers.extend([BUSINESS_ROW, 0])
    with pytest.raises(ApiError) as caught:
        await service.delete_business(
            world.databases, ME, BID, DeleteBusinessInput(confirm_name="Kulhad Co."),
            kb=world.kb, now=NOW,
        )
    assert caught.value.status == 404


# --- delete an account ------------------------------------------------------------------------


async def test_delete_account_turns_autopay_off_first(world):
    running = {"subscription_id": "s" * 32, "provider_id": "sub_1", "status": "active"}
    gateway = FakePaymentGateway()
    world.alpha.answers.extend([{"user_id": "user_abc", "created_at": NOW}, [running]])
    confirm = DeleteAccountInput(confirm="DELETE")
    await service.delete_account(world.databases, gateway, ME, confirm, kb=world.kb, now=NOW)
    assert gateway.cancelled == ["sub_1"]

    # The provider can't confirm it: nothing is deleted, so nobody pays for a deleted account.
    before = len(world.alpha.calls)
    gateway.error = PaymentError("razorpay 500")
    world.alpha.answers.extend([{"user_id": "user_abc", "created_at": NOW}, [running]])
    with pytest.raises(ApiError) as error:
        await service.delete_account(world.databases, gateway, ME, confirm, kb=world.kb, now=NOW)
    assert error.value.status == 503
    assert not any("deleted_at = :now" in c.sql for c in world.alpha.calls[before:])


async def test_delete_account_hides_all_businesses_then_the_account(world):
    world.alpha.answers.append({"user_id": "user_abc", "created_at": NOW})  # get_me

    out = await service.delete_account(
        world.databases, None, ME, DeleteAccountInput(confirm="DELETE"), kb=world.kb, now=NOW
    )

    assert out.deletes_on == date(2027, 1, 20)
    updates = [c for c in world.alpha.calls if c.method == "execute"]
    assert updates[0].sql.startswith("UPDATE businesses SET deleted_at = :now")
    assert "WHERE user_id = :user_id AND deleted_at IS NULL" in updates[0].sql
    assert updates[1].sql.startswith("UPDATE users SET deleted_at = :now")
    # The same moment on both, so restoring the account brings these businesses back.
    assert updates[0].params == updates[1].params == {"user_id": "user_abc", "now": NOW}
    assert world.deletes(world.alpha) == []


def test_account_deletion_needs_the_word_delete():
    for word in ["delete", "yes", "", "DELETE "]:
        with pytest.raises(ValueError):
            DeleteAccountInput(confirm=word)


# --- restore ----------------------------------------------------------------------------------


def _alone(deleted_at):
    """A deleted business whose owner's account is not deleted."""
    return {"user_id": "user_abc", "deleted_at": deleted_at, "owner_deleted_at": None}


async def _restore_business(world):
    return await service.restore_business(world.databases, BID, now=NOW, **world.with_kb)


async def _restore_account(world):
    return await service.restore_account(world.databases, "user_abc", now=NOW, **world.with_kb)


async def test_restore_business_inside_the_grace_period(world):
    world.alpha.answers.extend([_alone(RECENTLY), 1])
    result = await _restore_business(world)
    assert result.restored and result.message == "Restored."
    assert result.user_id == "user_abc"  # the owner, for the admin activity log
    update = world.alpha.calls[1]
    assert update.sql.startswith("UPDATE businesses SET deleted_at = NULL")
    assert update.params["cutoff"] == CUTOFF


async def test_restore_business_too_late(world):
    world.alpha.answers.extend([_alone(LONG_AGO), 0])
    result = await _restore_business(world)
    assert not result.restored and "Too late" in result.message


async def test_restore_business_of_a_deleted_account_says_restore_the_account(world):
    world.alpha.answers.append(
        {"user_id": "user_abc", "deleted_at": RECENTLY, "owner_deleted_at": RECENTLY}
    )
    result = await _restore_business(world)
    assert not result.restored and "restore the account" in result.message
    assert len(world.alpha.calls) == 1


async def test_restore_account_brings_back_its_businesses(world):
    hidden_with_it = [{"business_id": BID}, {"business_id": BID2}]
    world.alpha.answers.extend([{"deleted_at": RECENTLY}, hidden_with_it, 1, 2])
    result = await _restore_account(world)
    assert result.restored and result.message == "Restored, with 2 businesses."
    assert result.user_id == "user_abc"
    # Only the businesses hidden at the account's exact time; their KB files come back first.
    assert world.alpha.calls[1].params["deleted_at"] == RECENTLY
    assert world.kb.privacy_calls == [("restore", BID), ("restore", BID2)]
    user_update, business_update = world.alpha.calls[2], world.alpha.calls[3]
    assert user_update.sql.startswith("UPDATE users SET deleted_at = NULL")
    assert business_update.params["deleted_at"] == RECENTLY  # only those deleted with it


async def test_restore_account_too_late_changes_nothing(world):
    world.alpha.answers.append({"deleted_at": LONG_AGO})
    result = await _restore_account(world)
    assert not result.restored and "Too late" in result.message
    assert len(world.alpha.calls) == 1


async def test_restore_what_isnt_deleted(world):
    world.alpha.answers.extend([None, None])
    for result in [await _restore_business(world), await _restore_account(world)]:
        assert not result.restored and "Not found" in result.message


async def test_grace_period_ending_during_an_account_restore_says_too_late(world):
    # The account row was not updated (0 rows): no businesses are touched, and it is not
    # reported as restored.
    world.alpha.answers.extend([{"deleted_at": RECENTLY}, [], 0])
    result = await _restore_account(world)
    assert not result.restored and "Too late" in result.message
    assert len([c for c in world.alpha.calls if c.method == "execute"]) == 1


# --- what is waiting (admin Deletions page) ---------------------------------------------------


async def test_waiting_accounts_says_which_can_still_be_restored(world):
    world.alpha.answers.append([
        {"user_id": "user_old", "deleted_at": LONG_AGO, "businesses": 1},
        {"user_id": "user_abc", "deleted_at": RECENTLY, "businesses": 2},
    ])
    rows = await service.waiting(world.databases, accounts=True, offset=0, limit=26, now=NOW)
    assert [(r.user_id, r.can_restore, r.businesses) for r in rows] == [
        ("user_old", False, 1), ("user_abc", True, 2),
    ]
    assert rows[1].kind == "account" and rows[1].business_id is None
    assert rows[1].removed_after == RECENTLY + timedelta(days=service.GRACE_DAYS)
    call = world.alpha.calls[0]
    assert "FROM users u WHERE u.deleted_at IS NOT NULL" in call.sql
    assert call.params["offset"] == 0 and call.params["limit"] == 26


async def test_waiting_businesses_leaves_out_those_of_deleted_accounts(world):
    world.alpha.answers.append(
        [{"business_id": BID, "user_id": "user_abc", "name": "SAMPLE Chai", "deleted_at": RECENTLY}]
    )
    rows = await service.waiting(world.databases, accounts=False, offset=25, limit=26, now=NOW)
    assert rows[0].kind == "business" and rows[0].business_name == "SAMPLE Chai"
    assert rows[0].can_restore and rows[0].businesses == 0
    sql = world.alpha.calls[0].sql
    assert "b.deleted_at IS NOT NULL AND u.deleted_at IS NULL" in sql  # only alone
    assert world.alpha.calls[0].params["offset"] == 25
    assert world.deletes(world.alpha) == []


# --- the deletion job -------------------------------------------------------------------------


def _queue_business_purge(world, sessions_dbs=("sessions",)):
    """Answers for removing one business: still due, its sessions DBs, then row counts."""
    world.alpha.answers.extend([
        {"business_id": BID},  # still due
        [{"messages_db": name} for name in sessions_dbs],
        2, 3, 5, 2, 1, 1,  # model_usage, business_facts, documents, call_requests, chats,
        # businesses
    ])
    world.sessions_db.answers.extend([4, 2, 6])  # agent_outputs, verdicts, messages


async def test_dry_run_counts_and_removes_nothing(world):
    world.alpha.answers.extend([
        [{"business_id": BID}, {"business_id": BID2}],  # businesses due
        [{"user_id": "user_old"}],  # accounts due
        [{"business_id": BID, "deleted_at": LONG_AGO}],  # its businesses
    ])

    report = await service.purge(
        world.databases, world.accounts, apply=False, now=NOW, **world.with_kb
    )

    assert (report.applied, report.businesses, report.accounts) == (False, 2, 1)
    assert world.deletes(world.alpha) == [] and world.deletes(world.sessions_db) == []
    assert world.accounts.deleted == []
    assert world.alpha.calls[0].params["cutoff"] == CUTOFF  # only past the 30 days


async def test_a_business_is_removed_everywhere_children_first(world):
    world.alpha.answers.append([{"business_id": BID}])  # businesses due
    _queue_business_purge(world)
    world.alpha.answers.append([])  # no accounts due

    report = await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )

    assert report.businesses == 1
    assert world.deletes(world.sessions_db) == ["agent_outputs", "verdicts", "messages"]
    assert world.deletes(world.alpha) == ["model_usage", "business_facts", "documents",
                                          "call_requests", "chats", "businesses"]
    assert report.rows == {"agent_outputs": 4, "verdicts": 2, "messages": 6, "model_usage": 2,
                           "business_facts": 3, "documents": 5, "call_requests": 2, "chats": 1,
                           "businesses": 1}
    # Every statement is keyed by this one business (Rule 0).
    for call in [*world.alpha.calls, *world.sessions_db.calls]:
        if call.sql.startswith("DELETE"):
            assert "WHERE business_id = :business_id" in call.sql
            assert call.params["business_id"] == BID
    last = world.statements(world.alpha, "DELETE FROM businesses")[0]
    assert "deleted_at IS NOT NULL AND deleted_at < :cutoff" in last.sql  # guarded
    assert last.params["cutoff"] == CUTOFF


async def test_a_business_restored_meanwhile_is_left_alone(world):
    world.alpha.answers.extend([[{"business_id": BID}], None, []])  # due, then not due anymore
    report = await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )
    assert report.businesses == 0
    assert world.deletes(world.alpha) == [] and world.deletes(world.sessions_db) == []


async def test_an_unknown_sessions_db_stops_the_job(world):
    world.alpha.answers.extend([[{"business_id": BID}], {"business_id": BID},
                                [{"messages_db": "alpha"}]])
    with pytest.raises(RuntimeError):
        await service.purge(
            world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
        )
    assert world.deletes(world.alpha) == []


async def test_an_account_is_removed_with_its_clerk_account(world):
    world.alpha.answers.extend([
        [],  # no businesses due on their own (already removed)
        [{"user_id": "user_old"}],  # account due
        [],  # no businesses left
        5, 1,  # allowance_usage, consent_records
        1, 2,  # subscriptions, plan_orders: kept, without the person
        1,  # users
    ])

    report = await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )

    assert report.accounts == 1
    assert world.accounts.deleted == ["user_old"]
    assert world.deletes(world.alpha) == ["allowance_usage", "consent_records", "users"]
    for call in world.alpha.calls:
        if call.sql.startswith("DELETE"):
            assert "WHERE user_id = :user_id" in call.sql
            assert call.params["user_id"] == "user_old"
    [unlink] = world.statements(world.alpha, "UPDATE plan_orders")
    assert "SET user_id = NULL, link_url = NULL WHERE user_id = :user_id" in unlink.sql
    assert unlink.params == {"user_id": "user_old"}
    assert report.rows["plan_orders (person removed)"] == 2
    user_delete = world.statements(world.alpha, "DELETE FROM users")[0]
    assert "deleted_at IS NOT NULL AND deleted_at < :cutoff" in user_delete.sql


async def test_an_accounts_businesses_go_with_it(world):
    world.alpha.answers.extend([
        [],  # businesses due on their own: none (say the limit was reached)
        [{"user_id": "user_old"}],
        [{"business_id": BID, "deleted_at": LONG_AGO}],
    ])
    _queue_business_purge(world)
    # allowance_usage, consent_records, subscriptions and plan_orders (unlinked),
    # admin_activity (unlinked), users
    world.alpha.answers.extend([0, 1, 0, 0, 2, 1])

    report = await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )

    assert report.accounts == 1
    assert world.deletes(world.alpha) == ["model_usage", "business_facts", "documents",
                                          "call_requests", "chats", "businesses",
                                          "allowance_usage", "consent_records", "users"]
    # The admin activity log keeps its entries but no longer says about whom, before the user
    # row goes.
    [unlink] = [c for c in world.alpha.calls if c.sql.startswith("UPDATE admin_activity")]
    assert unlink.sql.endswith("WHERE subject_user_id = :user_id")
    assert unlink.params == {"user_id": "user_old"}
    assert report.rows["admin_activity (person removed)"] == 2
    order = [c.sql for c in world.alpha.calls]
    assert order.index(unlink.sql) < next(i for i, sql in enumerate(order)
                                          if sql.startswith("DELETE FROM users"))


async def test_clerk_failing_keeps_the_user_row_for_the_next_run(world):
    world.accounts.errors.append(AccountDirectoryError("clerk 500"))
    world.alpha.answers.extend([[], [{"user_id": "user_old"}], [], 0, 1])

    report = await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )

    assert (report.accounts, report.accounts_waiting) == (0, 1)
    assert "users" not in world.deletes(world.alpha)


async def test_without_the_clerk_key_accounts_wait(world):
    world.alpha.answers.extend([[], [{"user_id": "user_old"}], []])
    report = await service.purge(
        world.databases, None, apply=True, now=NOW, **world.with_kb
    )
    assert (report.accounts, report.accounts_waiting) == (0, 1)
    assert world.deletes(world.alpha) == []


async def test_an_account_with_a_live_business_is_skipped(world):
    world.alpha.answers.extend([
        [], [{"user_id": "user_old"}],
        [{"business_id": BID, "deleted_at": None}],  # should not happen: fail closed
    ])
    report = await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )
    assert report.accounts_waiting == 1
    assert world.deletes(world.alpha) == [] and world.accounts.deleted == []


async def test_an_accounts_business_inside_the_grace_period_blocks_it(world):
    world.alpha.answers.extend([
        [], [{"user_id": "user_old"}], [{"business_id": BID, "deleted_at": RECENTLY}],
    ])
    report = await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )
    assert report.accounts_waiting == 1 and world.accounts.deleted == []


async def test_each_run_is_capped(world):
    world.alpha.answers.extend([[], []])
    await service.purge(
        world.databases, world.accounts, apply=False, now=NOW, limit=7, **world.with_kb
    )
    assert world.alpha.calls[0].params["limit"] == 7
    assert world.alpha.calls[1].params["limit"] == 7


async def test_the_log_holds_counts_only(world, caplog):
    caplog.set_level("INFO")
    world.alpha.answers.append([{"business_id": BID}])
    _queue_business_purge(world)
    world.alpha.answers.append([])
    await service.purge(
        world.databases, world.accounts, apply=True, now=NOW, **world.with_kb
    )
    assert "deletion job done" in caplog.text
    assert BID not in caplog.text and "Kulhad" not in caplog.text
