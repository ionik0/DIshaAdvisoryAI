"""Admin dashboard, slice 1 (ANSWERS 119-126): the admin API's overview, founders list, founder
page and activity log. Fakes only: no real database, Clerk or Razorpay."""

import logging
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.adapters.fake.accounts import FakeAccountDirectory
from app.adapters.fake.database import FakeDatabase
from app.admin_main import create_admin_app
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.core.ports import Account, AccountDirectoryError
from app.core.security import ApiError
from app.features.admin import service
from app.features.admin.service import get_accounts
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


class World:
    def __init__(self):
        self.alpha = FakeDatabase()
        self.databases = Databases({"alpha": self.alpha})
        self.accounts = FakeAccountDirectory()
        self.accounts.accounts.extend([ASHA, RAVI])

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
        [{"plan": "starter", "founders": 3}],  # on a paid plan now
        [{"plan": "starter", "kind": "plan", "founders": 5, "purchases": 5, "tokens": 0}],
    ])
    out = await service.overview(world.databases, now=NOW)
    assert (out.founders.founders, out.founders.active_today, out.businesses) == (10, 4, 7)
    assert out.free_now == 7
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


# --- the admin API over HTTP -------------------------------------------------------------------


def _app(world, admins=(USER_ID,), accounts="fake"):
    app = create_admin_app(Settings(_env_file=None, app_env="production",
                                    admin_user_ids=list(admins)))
    app.dependency_overrides[get_databases] = lambda: world.databases
    if accounts == "fake":
        app.dependency_overrides[get_accounts] = lambda: world.accounts
    return app


@pytest.fixture
def client(world) -> TestClient:
    return TestClient(_app(world), headers=auth_header())


def test_overview_over_http(client, world):
    world.alpha.answers.extend([
        {"founders": 1, "new_this_week": 1, "active_today": 1}, {"n": 1}, [], [],
    ])
    response = client.get("/api/admin/overview")
    assert response.status_code == 200
    assert set(response.json()) == {"founders", "businesses", "free_now", "plans"}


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
    response = TestClient(app, headers=auth_header()).get("/api/admin/overview")
    assert response.status_code == 404
    assert world.alpha.calls == []


def test_the_admin_api_has_the_security_headers(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "x-request-id" in response.headers
