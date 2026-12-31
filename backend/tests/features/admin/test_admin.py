"""Admin dashboard (ANSWERS 119-131): slice 1, the admin API's overview, founders list, founder
page and activity log; slice 2, Check with Razorpay; slice 3, the Calls queue; slice 4, the
Deletions page with Restore. Fakes only: no real database, Clerk, Razorpay or KB."""

import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.adapters.fake.accounts import FakeAccountDirectory
from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.knowledge import FakeKnowledgeBase
from app.adapters.fake.payments import FakePaymentGateway
from app.admin_main import create_admin_app
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.core.ports import (
    Account,
    AccountDirectoryError,
    KnowledgeBaseError,
    PaymentError,
    PaymentState,
)
from app.core.security import ApiError
from app.features.admin import service
from app.features.admin.service import get_accounts
from app.features.billing.service import get_gateway
from app.features.knowledge.service import get_knowledge
from app.features.monitoring import service as monitoring
from app.features.users.service import CurrentUser
from app.main import create_app
from tests.clerk_test_keys import USER_ID, auth_header

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
ADMIN = CurrentUser(user_id="user_admin1")
ASHA = Account("user_asha1", "Asha SAMPLE", "asha@example.com", NOW)
RAVI = Account("user_ravi1", "Ravi SAMPLE", "ravi@example.com", NOW)
PAID = datetime(2026, 12, 1, 9, 0)
ENDS = datetime(2027, 3, 1, 9, 0)
OID = "a" * 32
RID = "c" * 32
BID = "b" * 32


class World:
    def __init__(self):
        self.alpha = FakeDatabase()
        self.databases = Databases({"alpha": self.alpha})
        self.accounts = FakeAccountDirectory()
        self.accounts.accounts.extend([ASHA, RAVI])
        self.gateway = FakePaymentGateway()
        self.kb = FakeKnowledgeBase()

    def activity(self) -> list:
        return [c for c in self.alpha.calls if c.sql.startswith("INSERT INTO admin_activity")]


@pytest.fixture
def world() -> World:
    return World()


# --- who may use it ----------------------------------------------------------------------------


async def test_someone_not_on_the_list_gets_404():
    settings = Settings(_env_file=None, admin_user_ids=["user_admin1"])
    with pytest.raises(ApiError) as err:
        await service.require_admin(CurrentUser(user_id="user_founder1"), settings)
    assert (err.value.status, err.value.code) == (404, "not_found")
    assert await service.require_admin(ADMIN, settings) == ADMIN


async def test_an_empty_list_lets_nobody_in():
    with pytest.raises(ApiError):
        await service.require_admin(ADMIN, Settings(_env_file=None))


@pytest.mark.parametrize("ids", [["not-a-clerk-id"], ["user_ok1", "user_bad id"], ["admin"]])
def test_admin_ids_must_look_like_clerk_ids(ids):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, admin_user_ids=ids)


def test_more_than_20_admins_is_refused():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, admin_user_ids=[f"user_a{i}" for i in range(21)])


# --- overview ----------------------------------------------------------------------------------


async def test_overview_counts(world):
    world.alpha.answers.extend([
        {"founders": 10, "new_this_week": 2, "active_today": 4},  # users
        {"n": 7},  # businesses
        {"n": 2},  # call requests waiting (the billing queries start last)
        [{"plan": "starter", "founders": 3}],  # on a paid plan now
        [{"plan": "starter", "kind": "plan", "founders": 5, "purchases": 5, "tokens": 0}],
    ])
    out = await service.overview(world.databases, now=NOW)
    assert (out.founders.founders, out.founders.active_today, out.businesses) == (10, 4, 7)
    assert (out.free_now, out.calls_waiting) == (7, 2)
    [waiting] = [c for c in world.alpha.calls if "FROM call_requests" in c.sql]
    assert "status = 'requested'" in waiting.sql
    assert (out.plans[0].plan, out.plans[0].on_it_now, out.plans[0].purchases) == (
        "starter", 3, 5)
    assert world.activity() == []  # numbers only: nothing about a person


# --- founders list ------------------------------------------------------------------------------


def _record(user_id, deleted_at=None, last_seen=PAID):
    return {"user_id": user_id, "created_at": NOW, "last_seen_on": last_seen,
            "deleted_at": deleted_at}


async def test_the_list_joins_clerk_with_our_records_in_two_queries(world):
    world.alpha.answers.extend([
        [_record("user_asha1"), _record("user_ravi1", deleted_at=NOW)],
        [{"user_id": "user_asha1", "plan": "starter", "paid_at": PAID, "plan_ends_at": ENDS}],
    ])
    page = await service.founders_page(world.databases, world.accounts, ADMIN, None, 0, now=NOW)
    asha, ravi = page.founders
    assert (asha.name, asha.email, asha.plan, asha.deleting) == (
        "Asha SAMPLE", "asha@example.com", "starter", False)
    assert asha.plan_ends_at == ENDS.replace(tzinfo=UTC)
    assert (ravi.plan, ravi.plan_ends_at, ravi.deleting) == ("free", None, True)
    assert page.has_more is False
    assert world.accounts.queries == [(None, 21, 0)]  # one more than a page
    selects = [c for c in world.alpha.calls if c.sql.startswith("SELECT")]
    assert len(selects) == 2  # whatever the page size: no query per founder
    [entry] = world.activity()
    assert entry.params["action"] == "listed_founders"
    assert entry.params["admin_user_id"] == "user_admin1"


async def test_a_search_is_logged_without_its_text(world, caplog):
    world.alpha.answers.extend([[], []])
    with caplog.at_level(logging.INFO):
        page = await service.founders_page(world.databases, world.accounts, ADMIN,
                                           "asha@example.com", 0, now=NOW)
    assert [f.user_id for f in page.founders] == ["user_asha1"]
    assert page.founders[0].joined_at is None  # signed up in Clerk, never accepted the terms
    [entry] = world.activity()
    assert entry.params["action"] == "searched_founders"
    assert "asha" not in str(entry.params)
    assert "asha" not in caplog.text.lower()


async def test_has_more_when_clerk_has_another_page(world):
    world.accounts.accounts = [Account(f"user_n{i}", None, None, None) for i in range(25)]
    world.alpha.answers.extend([[], []])
    page = await service.founders_page(world.databases, world.accounts, ADMIN, None, 0, now=NOW)
    assert (len(page.founders), page.has_more) == (20, True)


async def test_clerk_down_is_an_account_error_and_logs_nothing(world):
    world.accounts.errors.append(AccountDirectoryError("clerk 500"))
    with pytest.raises(AccountDirectoryError):
        await service.founders_page(world.databases, world.accounts, ADMIN, None, 0, now=NOW)
    assert world.activity() == []


# --- one founder ---------------------------------------------------------------------------------


def _queue_detail(world, record=True):
    # The queries run at the same time; this is the order the fake database is asked in (the
    # billing queries start last, as they run at the same time among themselves too).
    world.alpha.answers.extend([
        [_record("user_asha1")] if record else [],  # our record
        {"n": 2},  # businesses
        {"plan": "starter", "paid_at": PAID, "plan_ends_at": ENDS},  # the active plan
        [],  # autopay: none
        [],  # tokens: none
        [{"order_id": "o" * 32, "plan": "starter", "tokens": 0, "amount_paise": 29900,
          "status": "paid", "subscription_id": None, "created_at": PAID, "paid_at": PAID,
          "plan_ends_at": ENDS}],
        [],  # autopay setups: none
    ])


async def test_the_founder_page_and_its_activity_entry(world):
    _queue_detail(world)
    out = await service.founder_detail(world.databases, world.accounts, ADMIN, "user_asha1",
                                       now=NOW)
    assert (out.email, out.businesses, out.billing.plan) == ("asha@example.com", 2, "starter")
    assert out.billing.ends_at == ENDS.replace(tzinfo=UTC)
    assert out.billing.payments[0].amount_inr == Decimal("299.00")
    [entry] = world.activity()
    assert (entry.params["action"], entry.params["subject_user_id"]) == (
        "viewed_founder", "user_asha1")


async def test_an_unknown_founder_is_404_and_not_logged(world):
    world.accounts.accounts = []
    world.alpha.answers.extend([[], {"n": 0}, None, [], [], []])
    with pytest.raises(ApiError) as err:
        await service.founder_detail(world.databases, world.accounts, ADMIN, "user_nobody1",
                                     now=NOW)
    assert err.value.status == 404
    assert world.activity() == []


async def test_the_activity_log_lists_newest_first(world):
    world.alpha.answers.append([{"activity_id": "a" * 32, "admin_user_id": "user_admin1",
                                 "action": "viewed_founder", "subject_user_id": None,
                                 "created_at": NOW}])
    [entry] = await service.activity(world.databases)
    assert (entry.action, entry.subject_user_id) == ("viewed_founder", None)
    [query] = world.alpha.calls
    assert "ORDER BY created_at DESC" in query.sql and query.params["limit"] == 50


# --- Check with Razorpay (slice 2) --------------------------------------------------------------


def _unpaid_order(status="created"):
    return {"order_id": OID, "user_id": "user_asha1", "plan": "starter", "tokens": 0,
            "amount_paise": 29900, "status": status, "link_id": "plink_1",
            "link_url": "https://rzp.io/i/1", "paid_at": PAID if status == "paid" else None,
            "plan_ends_at": ENDS if status == "paid" else None}


def _paid_at_razorpay():
    return PaymentState(link_id="plink_1", order_id=OID, amount_paise=29900, currency="INR",
                        paid=True, payment_id="pay_1")


async def test_a_check_records_the_payment_and_the_activity(world, caplog):
    world.gateway.state = _paid_at_razorpay()
    world.alpha.answers.extend([_unpaid_order(), _unpaid_order(), 1, _unpaid_order("paid")])
    with caplog.at_level(logging.INFO):
        out = await service.check_payment(world.databases, world.gateway, ADMIN, "user_asha1",
                                          OID, now=NOW)
    assert out.outcome == "now_paid"
    [entry] = world.activity()
    assert entry.params["action"] == "checked_payment"
    assert (entry.params["admin_user_id"], entry.params["subject_user_id"]) == (
        "user_admin1", "user_asha1")
    [line] = [r for r in caplog.records if r.getMessage() == "admin payment check"]
    assert (line.order_id, line.outcome) == (OID, "now_paid")


async def test_a_check_that_finds_no_payment_is_logged_too(world):
    world.gateway.state = PaymentState(link_id="plink_1", order_id=OID, amount_paise=29900,
                                       currency="INR", paid=False, payment_id=None)
    world.alpha.answers.append(_unpaid_order())
    out = await service.check_payment(world.databases, world.gateway, ADMIN, "user_asha1", OID,
                                      now=NOW)
    assert out.outcome == "not_paid"
    assert [e.params["action"] for e in world.activity()] == ["checked_payment"]
    assert not [c for c in world.alpha.calls if "SET status = 'paid'" in c.sql]


async def test_another_founders_order_is_404_and_not_logged(world):
    world.alpha.answers.extend([None, None])
    with pytest.raises(ApiError) as err:
        await service.check_payment(world.databases, world.gateway, ADMIN, "user_asha1", OID,
                                    now=NOW)
    assert err.value.status == 404
    assert world.activity() == [] and world.gateway.asked == []


async def test_razorpay_down_is_503_and_not_logged(world):
    world.gateway.error = PaymentError("timeout")
    world.alpha.answers.append(_unpaid_order())
    with pytest.raises(ApiError) as err:
        await service.check_payment(world.databases, world.gateway, ADMIN, "user_asha1", OID,
                                    now=NOW)
    assert err.value.status == 503
    assert world.activity() == []


# --- Calls queue (slice 3) ----------------------------------------------------------------------


def _call(user_id="user_asha1", status="requested", request_id=RID):
    return {"request_id": request_id, "business_id": BID, "user_id": user_id,
            "note": "SAMPLE pricing for my kulhad chai stall", "status": status,
            "period_start": PAID, "created_at": PAID, "closed_at": None}


async def test_the_calls_queue_adds_names_and_business_names(world):
    world.alpha.answers.extend([
        [_call(), _call("user_ravi1", request_id="d" * 32)],  # the page
        [{"business_id": BID, "name": "SAMPLE Chai Co"}],  # business names
    ])
    page = await service.calls_page(world.databases, world.accounts, closed=False, offset=0)
    assert [c.name for c in page.calls] == ["Asha SAMPLE", "Ravi SAMPLE"]
    assert page.calls[0].business_name == "SAMPLE Chai Co"
    assert (page.names_shown, page.has_more) == (True, False)
    assert page.calls[0].note == "SAMPLE pricing for my kulhad chai stall"
    # One query for the page, one for business names; one Clerk lookup for both founders.
    assert len(world.alpha.calls) == 2
    assert world.alpha.calls[0].params["limit"] == 21  # one more than a page


async def test_the_calls_queue_works_without_clerk(world):
    world.alpha.answers.extend([[_call()], []])
    page = await service.calls_page(world.databases, None, closed=False, offset=0)
    assert page.names_shown is False
    assert (page.calls[0].name, page.calls[0].email) == (None, None)


async def test_the_calls_queue_survives_clerk_being_down(world, caplog):
    world.accounts.errors.append(AccountDirectoryError("clerk 500"))
    world.alpha.answers.extend([[_call()], []])
    page = await service.calls_page(world.databases, world.accounts, closed=True, offset=0)
    assert page.names_shown is False and len(page.calls) == 1
    assert "call queue shown without names" in caplog.text


async def test_the_calls_queue_has_more_after_20(world):
    world.alpha.answers.extend([[_call(request_id=f"{i:032x}") for i in range(21)], []])
    page = await service.calls_page(world.databases, world.accounts, closed=False, offset=0)
    assert (len(page.calls), page.has_more) == (20, True)


async def test_mark_done_is_written_to_the_activity_log(world):
    world.alpha.answers.extend([_call(), 1])
    row = await service.mark_call_done(world.databases, ADMIN, RID, now=NOW)
    assert row.status == "done"
    [entry] = world.activity()
    assert (entry.params["action"], entry.params["subject_user_id"]) == (
        "marked_call_done", "user_asha1")


async def test_cancel_gives_the_call_back_and_is_logged(world):
    world.alpha.answers.extend([_call(), 1, 1])
    row = await service.cancel_call(world.databases, ADMIN, RID, now=NOW)
    assert row.status == "cancelled"
    assert [c for c in world.alpha.calls if c.sql.startswith("UPDATE allowance_usage")]
    assert [e.params["action"] for e in world.activity()] == ["cancelled_call"]


async def test_closing_a_closed_request_is_409_and_not_logged(world):
    world.alpha.answers.extend([_call("user_asha1", "done"), 0])
    with pytest.raises(ApiError) as err:
        await service.cancel_call(world.databases, ADMIN, RID, now=NOW)
    assert err.value.status == 409
    assert world.activity() == []


# --- deletions (slice 4) ------------------------------------------------------------------------

RECENTLY = NOW - timedelta(days=5)  # inside the 30 days
LONG_AGO = NOW - timedelta(days=31)  # past them: removed at the next run


def _deleted_account(user_id="user_asha1", deleted_at=RECENTLY, businesses=2):
    return {"user_id": user_id, "deleted_at": deleted_at, "businesses": businesses}


def _deleted_business(deleted_at=RECENTLY):
    return {"business_id": BID, "user_id": "user_ravi1", "name": "SAMPLE Chai Co",
            "deleted_at": deleted_at}


async def test_the_deletions_page_lists_accounts_with_names(world):
    world.alpha.answers.append([_deleted_account(), _deleted_account("user_ravi1", LONG_AGO, 0)])
    page = await service.deletions_page(world.databases, world.accounts, True, 0, now=NOW)
    asha, ravi = page.deletions
    assert (asha.name, asha.email, asha.businesses, asha.can_restore) == (
        "Asha SAMPLE", "asha@example.com", 2, True)
    assert asha.removed_after == RECENTLY + timedelta(days=30)
    assert ravi.can_restore is False  # past 30 days: no Restore, removed at the next run
    assert (page.names_shown, page.has_more) == (True, False)
    assert len(world.alpha.calls) == 1 and world.alpha.calls[0].params["limit"] == 21
    assert world.activity() == []  # looking changes nothing


async def test_the_deletions_page_lists_businesses_deleted_alone(world):
    world.alpha.answers.append([_deleted_business()])
    page = await service.deletions_page(world.databases, world.accounts, False, 0, now=NOW)
    [row] = page.deletions
    assert (row.kind, row.business_name, row.name) == ("business", "SAMPLE Chai Co", "Ravi SAMPLE")
    assert "u.deleted_at IS NULL" in world.alpha.calls[0].sql


async def test_the_deletions_page_survives_clerk_being_down(world, caplog):
    world.accounts.errors.append(AccountDirectoryError("clerk 500"))
    world.alpha.answers.append([_deleted_account()])
    page = await service.deletions_page(world.databases, world.accounts, True, 0, now=NOW)
    assert page.names_shown is False and page.deletions[0].name is None
    assert "deletions page shown without names" in caplog.text


async def test_the_deletions_page_has_more_after_20(world):
    world.alpha.answers.append([_deleted_account(f"user_a{i}") for i in range(21)])
    page = await service.deletions_page(world.databases, None, True, 0, now=NOW)
    assert (len(page.deletions), page.has_more, page.names_shown) == (20, True, False)


async def test_restoring_a_business_asks_the_kb_first_and_is_logged(world):
    world.alpha.answers.extend([
        {"user_id": "user_ravi1", "deleted_at": RECENTLY, "owner_deleted_at": None}, 1, 1,
    ])
    out = await service.restore_business(world.databases, world.kb, True, ADMIN, BID, now=NOW)
    assert (out.restored, out.message) == (True, "Restored.")
    assert world.kb.privacy_calls == [("restore", BID)]
    [entry] = world.activity()
    assert entry.params["action"] == "restored_business"
    assert entry.params["subject_user_id"] == "user_ravi1"  # the owner, never the business


async def test_a_refused_restore_changes_nothing_and_is_not_in_the_activity_log(world):
    world.alpha.answers.append(
        {"user_id": "user_ravi1", "deleted_at": LONG_AGO, "owner_deleted_at": None}
    )
    out = await service.restore_business(world.databases, world.kb, True, ADMIN, BID, now=NOW)
    assert out.restored is False and "Too late" in out.message
    assert world.kb.privacy_calls == [] and world.activity() == []
    assert not any(c.method == "execute" for c in world.alpha.calls)


async def test_restore_needs_the_kb_in_production(world):
    world.alpha.answers.append(
        {"user_id": "user_ravi1", "deleted_at": RECENTLY, "owner_deleted_at": None}
    )
    out = await service.restore_business(world.databases, None, True, ADMIN, BID, now=NOW)
    assert out.restored is False and "Nothing changed" in out.message
    assert world.activity() == []


async def test_restoring_an_account_brings_its_businesses_and_is_logged(world):
    world.alpha.answers.extend([
        {"deleted_at": RECENTLY}, [{"business_id": BID}], 1, 1, 1,
    ])
    out = await service.restore_account(
        world.databases, world.kb, True, ADMIN, "user_asha1", now=NOW
    )
    assert (out.restored, out.message) == (True, "Restored, with 1 businesses.")
    [entry] = world.activity()
    assert entry.params["action"] == "restored_account"
    assert entry.params["subject_user_id"] == "user_asha1"


# --- the admin API over HTTP -------------------------------------------------------------------


def _app(world, admins=(USER_ID,), accounts="fake", payments="fake", kb="fake"):
    app = create_admin_app(Settings(_env_file=None, app_env="production",
                                    admin_user_ids=list(admins)))
    app.dependency_overrides[get_databases] = lambda: world.databases
    if accounts == "fake":
        app.dependency_overrides[get_accounts] = lambda: world.accounts
    if payments == "fake":
        app.dependency_overrides[get_gateway] = lambda: world.gateway
    if kb == "fake":
        app.dependency_overrides[get_knowledge] = lambda: world.kb
    return app


CHECK = f"/api/admin/founders/user_asha1/payments/{OID}/check"


def test_check_over_http(client, world):
    world.gateway.state = _paid_at_razorpay()
    world.alpha.answers.extend([_unpaid_order(), _unpaid_order(), 1, _unpaid_order("paid")])
    response = client.post(CHECK, json={})
    assert response.status_code == 200
    body = response.json()
    assert body == {"order_id": OID, "autopay": False, "outcome": "now_paid",
                    "plan_ends_at": "2027-03-01T09:00:00Z"}  # no payment link


def test_check_needs_an_admin(world):
    client = TestClient(_app(world, admins=["user_admin1"]), headers=auth_header())
    assert client.post(CHECK, json={}).status_code == 404
    assert world.alpha.calls == [] and world.gateway.asked == []
    assert TestClient(_app(world)).post(CHECK, json={}).status_code == 401


@pytest.mark.parametrize("path", [
    "/api/admin/founders/user_asha1/payments/ABC/check",
    f"/api/admin/founders/user_asha1/payments/{'g' * 32}/check",
    f"/api/admin/founders/user_asha1/payments/{'a' * 33}/check",
    f"/api/admin/founders/asha/payments/{OID}/check",
])
def test_check_with_bad_ids_is_422(client, world, path):
    assert client.post(path, json={}).status_code == 422
    assert world.alpha.calls == []


def test_check_without_razorpay_keys_is_503(world):
    client = TestClient(_app(world, payments=None), headers=auth_header())
    response = client.post(CHECK, json={})
    assert response.status_code == 503
    assert response.json()["code"] == "payments_unavailable"
    assert world.alpha.calls == []


def test_check_is_post_only(client):
    assert client.get(CHECK).status_code == 405


def test_calls_queue_over_http(client, world):
    world.alpha.answers.extend([[_call()], [{"business_id": BID, "name": "SAMPLE Chai Co"}]])
    response = client.get("/api/admin/call-requests", params={"status": "open"})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"calls", "offset", "has_more", "names_shown"}
    assert set(body["calls"][0]) == {
        "request_id", "user_id", "name", "email", "business_id", "business_name", "note",
        "status", "created_at", "closed_at"}  # no period_start


def test_calls_queue_without_clerk_still_works_over_http(world):
    world.alpha.answers.extend([[_call()], []])
    client = TestClient(_app(world, accounts=None), headers=auth_header())
    response = client.get("/api/admin/call-requests")
    assert response.status_code == 200 and response.json()["names_shown"] is False


@pytest.mark.parametrize("params", [
    {"status": "all"}, {"status": "<b>"}, {"offset": -1}, {"offset": 10_001},
])
def test_calls_queue_bad_params_are_422(client, world, params):
    assert client.get("/api/admin/call-requests", params=params).status_code == 422
    assert world.alpha.calls == []


@pytest.mark.parametrize(("action", "logged"), [("done", "marked_call_done"),
                                                ("cancel", "cancelled_call")])
def test_closing_over_http(client, world, action, logged):
    world.alpha.answers.extend([_call(), 1, 1])
    response = client.post(f"/api/admin/call-requests/{RID}/{action}", json={})
    assert response.status_code == 200
    assert response.json()["status"] == ("done" if action == "done" else "cancelled")
    assert [e.params["action"] for e in world.activity()] == [logged]


def test_closing_twice_over_http_is_409(client, world):
    world.alpha.answers.extend([_call("user_asha1", "done"), 0])
    response = client.post(f"/api/admin/call-requests/{RID}/done", json={})
    assert (response.status_code, response.json()["code"]) == (409, "call_closed")


def test_closing_an_unknown_request_is_404(client, world):
    world.alpha.answers.append(None)
    assert client.post(f"/api/admin/call-requests/{RID}/cancel", json={}).status_code == 404


@pytest.mark.parametrize("request_id", ["abc", "C" * 32, "c" * 31, "g" * 32])
def test_closing_with_a_bad_id_is_422(client, world, request_id):
    response = client.post(f"/api/admin/call-requests/{request_id}/done", json={})
    assert response.status_code == 422
    assert world.alpha.calls == []


def test_calls_need_an_admin(world):
    not_admin = TestClient(_app(world, admins=["user_admin1"]), headers=auth_header())
    assert not_admin.get("/api/admin/call-requests").status_code == 404
    assert not_admin.post(f"/api/admin/call-requests/{RID}/done", json={}).status_code == 404
    assert not_admin.post(f"/api/admin/call-requests/{RID}/cancel", json={}).status_code == 404
    signed_out = TestClient(_app(world))
    assert signed_out.get("/api/admin/call-requests").status_code == 401
    assert world.alpha.calls == []


RESTORE_BUSINESS = f"/api/admin/deletions/businesses/{BID}/restore"
RESTORE_ACCOUNT = "/api/admin/deletions/accounts/user_asha1/restore"


def test_deletions_over_http(client, world):
    world.alpha.answers.append([_deleted_business()])
    response = client.get("/api/admin/deletions", params={"kind": "businesses"})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"deletions", "offset", "has_more", "names_shown"}
    assert set(body["deletions"][0]) == {
        "kind", "user_id", "name", "email", "business_id", "business_name", "businesses",
        "deleted_at", "removed_after", "can_restore"}


@pytest.mark.parametrize("params", [
    {"kind": "all"}, {"kind": "<b>"}, {"offset": -1}, {"offset": 10_001},
])
def test_deletions_bad_params_are_422(client, world, params):
    assert client.get("/api/admin/deletions", params=params).status_code == 422
    assert world.alpha.calls == []


def test_restore_over_http(client, world):
    world.alpha.answers.extend([
        {"user_id": "user_ravi1", "deleted_at": RECENTLY, "owner_deleted_at": None}, 1, 1,
    ])
    response = client.post(RESTORE_BUSINESS, json={})
    assert response.status_code == 200
    assert response.json() == {"restored": True, "message": "Restored."}
    assert [e.params["action"] for e in world.activity()] == ["restored_business"]


def test_restore_when_the_kb_is_down_over_http(client, world):
    world.alpha.answers.append({"deleted_at": RECENTLY})
    world.alpha.answers.append([{"business_id": BID}])
    world.kb.privacy_answers.append(KnowledgeBaseError("kb 500 secret detail"))
    response = client.post(RESTORE_ACCOUNT, json={})
    assert response.status_code == 200
    body = response.json()
    assert body["restored"] is False and "secret" not in response.text
    assert world.activity() == []


def test_restore_without_the_kb_in_production_changes_nothing(world):
    world.alpha.answers.append(
        {"user_id": "user_ravi1", "deleted_at": RECENTLY, "owner_deleted_at": None}
    )
    client = TestClient(_app(world, kb=None), headers=auth_header())
    response = client.post(RESTORE_BUSINESS, json={})
    assert response.json()["restored"] is False
    assert not any(c.method == "execute" for c in world.alpha.calls)


@pytest.mark.parametrize("path", [
    "/api/admin/deletions/businesses/abc/restore",
    f"/api/admin/deletions/businesses/{'B' * 32}/restore",
    f"/api/admin/deletions/businesses/{'b' * 33}/restore",
    "/api/admin/deletions/accounts/asha/restore",
    "/api/admin/deletions/accounts/user_a-b/restore",
])
def test_restore_with_a_bad_id_is_422(client, world, path):
    assert client.post(path, json={}).status_code == 422
    assert world.alpha.calls == [] and world.kb.privacy_calls == []


def test_restore_is_post_only(client):
    assert client.get(RESTORE_BUSINESS).status_code == 405


def test_deletions_need_an_admin(world):
    not_admin = TestClient(_app(world, admins=["user_admin1"]), headers=auth_header())
    assert not_admin.get("/api/admin/deletions").status_code == 404
    assert not_admin.post(RESTORE_BUSINESS, json={}).status_code == 404
    assert not_admin.post(RESTORE_ACCOUNT, json={}).status_code == 404
    signed_out = TestClient(_app(world))
    assert signed_out.get("/api/admin/deletions").status_code == 401
    assert signed_out.post(RESTORE_ACCOUNT, json={}).status_code == 401
    assert world.alpha.calls == [] and world.kb.privacy_calls == []


@pytest.fixture
def client(world) -> TestClient:
    return TestClient(_app(world), headers=auth_header())


def test_evaluation_access_and_snapshot(world, tmp_path):
    path = tmp_path / "admin.json"
    snapshot = {
        "generated": NOW.isoformat(), "revision": "local", "passed": 12, "failed": 0,
        "skipped": 0, "incomplete": False,
        "cases": [{"id": "cmo-campus", "status": "untested", "source": "missing"}],
    }
    url = "/api/admin/evaluations"
    app = _app(world)
    app.state.settings.evaluation_snapshot = str(path)
    api = TestClient(app, headers=auth_header())
    assert TestClient(app).get(url).status_code == 401
    assert TestClient(_app(world, admins=()), headers=auth_header()).get(url).status_code == 404
    assert api.post(url).status_code == 405
    assert api.get(url).json()["report_state"] == "missing"
    path.write_text(json.dumps(snapshot))
    result = api.get(url).json()
    assert result["report_state"] == "available"
    assert result["snapshot"]["cases"] == snapshot["cases"]
    path.write_text(json.dumps({**snapshot, "question": "private"}))
    response = api.get(url)
    assert response.json()["report_state"] == "invalid"
    assert "private" not in response.text
    assert not world.alpha.calls


async def test_monitoring_rollup_and_outage():
    counters = FakeCounters()
    await monitoring.record(counters, "answered", False, 90, 3, 500)
    await monitoring.record(counters, "failed", True, 10, 0, 0)
    await monitoring.record(counters, "unfinished", False, 25, 1, 200)
    await monitoring.feedback(counters, "helpful")
    await monitoring.feedback(counters, "wrong")
    await monitoring.feedback(counters, "unrecognised")
    days = await monitoring.history(counters)
    assert days and len(days) == 7
    today = days[0]
    assert (today.helpful, today.wrong) == (1, 1)
    assert not any("unrecognised" in key for key in counters.values)
    assert (today.answered, today.failed, today.busy, today.interrupted) == (1, 1, 1, 1)
    assert (today.calls, today.tokens, today.elapsed_ms) == (4, 700, 125)
    assert set(counters.expiry.values()) == {604800}
    counters.available = False
    await monitoring.record(counters, "answered", False, 20, 1, 10)
    assert await monitoring.history(counters) is None


def test_overview_over_http(client, world):
    world.alpha.answers.extend([
        {"founders": 1, "new_this_week": 1, "active_today": 1}, {"n": 1}, {"n": 0}, [], [],
    ])
    response = client.get("/api/admin/overview")
    assert response.status_code == 200
    assert set(response.json()) == {"founders", "businesses", "free_now", "plans",
                                    "calls_waiting"}


def test_founders_over_http(client, world):
    world.alpha.answers.extend([[], []])
    response = client.get("/api/admin/founders", params={"q": "ravi", "offset": 0})
    assert response.status_code == 200
    body = response.json()
    assert [f["user_id"] for f in body["founders"]] == ["user_ravi1"]
    assert set(body["founders"][0]) == {
        "user_id", "name", "email", "signed_up_at", "joined_at", "last_seen_on", "plan",
        "plan_name", "plan_ends_at", "deleting"}


def test_founder_page_over_http(client, world):
    _queue_detail(world)
    response = client.get("/api/admin/founders/user_asha1")
    assert response.status_code == 200
    payment = response.json()["billing"]["payments"][0]
    assert payment["amount_inr"] == "299.00"
    assert "link_url" not in payment and "payment_url" not in payment


def test_activity_over_http(client, world):
    world.alpha.answers.append([])
    assert client.get("/api/admin/activity").json() == []


@pytest.mark.parametrize("path", [
    "/api/admin/overview", "/api/admin/founders", "/api/admin/founders/user_asha1",
    "/api/admin/activity",
])
def test_a_signed_in_founder_not_on_the_list_gets_404_everywhere(world, path):
    client = TestClient(_app(world, admins=["user_admin1"]), headers=auth_header())
    response = client.get(path)
    assert response.status_code == 404
    assert world.alpha.calls == [] and world.accounts.queries == []


def test_sign_in_is_needed(world):
    client = TestClient(_app(world))
    for path in ["/api/admin/overview", "/api/admin/founders", "/api/admin/activity"]:
        assert client.get(path).status_code == 401


@pytest.mark.parametrize("params", [
    {"q": "<script>"}, {"q": "a" * 101}, {"q": ""}, {"q": "x;DROP"},
    {"offset": -1}, {"offset": 10_001}, {"offset": "ten"},
])
def test_bad_search_or_paging_is_422_and_not_echoed(client, world, params):
    response = client.get("/api/admin/founders", params=params)
    assert response.status_code == 422
    assert "script" not in response.text and "DROP" not in response.text
    assert world.accounts.queries == []


@pytest.mark.parametrize("user_id", ["asha", "user_", "USER_abc", "user_a-b"])
def test_bad_founder_ids_are_422(client, user_id):
    assert client.get(f"/api/admin/founders/{user_id}").status_code == 422


def test_without_the_clerk_key_the_list_is_503(world):
    client = TestClient(_app(world, accounts=None), headers=auth_header())
    response = client.get("/api/admin/founders")
    assert response.status_code == 503
    assert response.json()["code"] == "accounts_unavailable"


def test_clerk_down_over_http_is_a_plain_503(client, world):
    world.accounts.errors.append(AccountDirectoryError("clerk 500 secret detail"))
    response = client.get("/api/admin/founders")
    assert response.status_code == 503
    assert "clerk" not in response.text.lower()


def test_posts_are_not_allowed(client):
    assert client.post("/api/admin/founders", json={}).status_code == 405


def test_the_founders_api_has_no_admin_endpoints(world):
    app = create_app(Settings(_env_file=None, app_env="production", admin_user_ids=[USER_ID]))
    app.dependency_overrides[get_databases] = lambda: world.databases
    founders_api = TestClient(app, headers=auth_header())
    assert founders_api.get("/api/admin/overview").status_code == 404
    assert founders_api.post(CHECK, json={}).status_code == 404
    assert founders_api.get("/api/admin/call-requests").status_code == 404
    assert founders_api.post(f"/api/admin/call-requests/{RID}/done", json={}).status_code == 404
    assert founders_api.get("/api/admin/deletions").status_code == 404
    assert founders_api.post(RESTORE_BUSINESS, json={}).status_code == 404
    assert founders_api.post(RESTORE_ACCOUNT, json={}).status_code == 404
    assert world.alpha.calls == [] and world.kb.privacy_calls == []


def test_the_admin_api_has_the_security_headers(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "x-request-id" in response.headers
