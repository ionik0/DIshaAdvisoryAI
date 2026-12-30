"""Consultant calls: the Personalised Call page and requests for a plan's included calls
(ANSWERS 113-115). Fakes only: no real database, Redis or Clerk."""

import logging
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.security import ApiError
from app.features.billing.service import FREE, ActivePlan, active_plan
from app.features.consent.config import CONSENT_VERSION
from app.features.consultant import service
from app.features.consultant.models import CallRequestInput
from app.features.plans.service import get_plan
from app.features.users.service import CurrentUser
from app.main import create_app
from tests.clerk_test_keys import auth_header

pytestmark = pytest.mark.anyio

WHEN = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
PERIOD = datetime(2026, 12, 24, 9, 0)  # the Starter purchase moment as quotas stores it (UTC)
ME = CurrentUser(user_id="user_abc")
BID = "b" * 32
RID = "c" * 32
STARTER = ActivePlan(plan=get_plan("starter"), started_at=WHEN)
PRO_YEARLY = ActivePlan(plan=get_plan("pro_yearly"), started_at=WHEN)
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": None, "users_count": None,
    "paying_users": None, "created_at": WHEN,
}
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}
NOTE = "SAMPLE pricing for my kulhad chai stall"
URL = f"/api/businesses/{BID}/call-requests"


def _request_row(status="requested", note=NOTE) -> dict:
    return {"request_id": RID, "business_id": BID, "user_id": "user_abc", "note": note,
            "status": status, "period_start": PERIOD, "created_at": WHEN, "closed_at": None}


class World:
    def __init__(self):
        self.alpha = FakeDatabase()
        self.databases = Databases({"alpha": self.alpha})
        self.counters = FakeCounters()

    async def request(self, active=STARTER, note=NOTE):
        return await service.request_call(
            self.databases, self.counters, ME, active, BID, CallRequestInput(note=note), now=WHEN
        )

    async def cancel(self):
        return await service.cancel(self.databases, self.counters, ME, BID, RID, now=WHEN)

    def statements(self, start: str) -> list:
        return [c for c in self.alpha.calls if c.sql.startswith(start)]


@pytest.fixture
def world() -> World:
    return World()


# --- the page -----------------------------------------------------------------------------------


def _settings(**change) -> Settings:
    return Settings(_env_file=None, **change)


async def test_page_shows_the_calls_left_and_the_contact(world):
    world.alpha.answers.append({"used": Decimal(1), "carried_in": Decimal(0)})
    settings = _settings(consultant_phone="+919876543210", consultant_email="calls@example.com",
                         consultant_topmate_url="https://topmate.io/sample_disha")
    page = await service.consultant_page(settings, world.databases, ME, STARTER, now=WHEN)
    assert (page.calls_in_plan, page.calls_left, page.refills_at) == (1, 0, None)
    assert page.contact.phone == "+919876543210"
    assert page.contact.topmate_url == "https://topmate.io/sample_disha"
    assert (page.extra_call_inr, page.extra_call_promo_inr) == (99, 9)
    [call] = world.alpha.calls  # one query, for this founder's calls in this period
    assert call.params == {"user_id": "user_abc", "kind": "call", "period_start": PERIOD}


async def test_page_on_free_needs_no_query_and_has_no_contact_until_set(world):
    page = await service.consultant_page(_settings(), world.databases, ME, FREE, now=WHEN)
    assert (page.calls_in_plan, page.calls_left) == (0, 0)
    assert (page.contact.phone, page.contact.email, page.contact.topmate_url) == (None, None, None)
    assert world.alpha.calls == []


async def test_pro_calls_refill_every_month(world):
    world.alpha.answers.append(None)  # nothing used yet
    page = await service.consultant_page(_settings(), world.databases, ME, PRO_YEARLY, now=WHEN)
    assert (page.calls_in_plan, page.calls_left) == (2, 2)
    assert page.refills_at == datetime(2027, 1, 24, 9, 0, tzinfo=UTC)


@pytest.mark.parametrize("change", [
    {"consultant_phone": "9876543210"},  # no +91
    {"consultant_phone": "+911234567890"},  # not a mobile number
    {"consultant_phone": "tel:+919876543210"},
    {"consultant_email": "not-an-email"},
    {"consultant_email": "a@b.c\nBcc: x@y.z"},
    {"consultant_topmate_url": "http://topmate.io/sample"},  # not https
    {"consultant_topmate_url": "https://topmate.io.evil.example/sample"},
    {"consultant_topmate_url": "https://evil.example/topmate.io/sample"},
    {"consultant_topmate_url": "javascript:alert(1)"},
    {"consultant_topmate_url": "https://topmate.io/sample?next=https://evil.example"},
])
def test_contact_settings_with_a_bad_shape_stop_the_app(change):
    with pytest.raises(ValidationError):
        _settings(**change)


# --- requesting a call -------------------------------------------------------------------------


async def test_a_request_takes_one_call_and_is_saved(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1, 1])  # the business, take the call, insert
    out = await world.request()
    assert (out.status, out.note, out.business_id) == ("requested", NOTE, BID)
    assert len(out.request_id) == 32
    [take] = world.statements("MERGE INTO allowance_usage")
    assert take.params == {"user_id": "user_abc", "kind": "call", "period_start": PERIOD,
                           "limit": 1, "carried_in": 0}  # calls never carry over
    [insert] = world.statements("INSERT INTO call_requests")
    assert insert.params["period_start"] == PERIOD  # so a cancel gives back to this period
    assert insert.params["note"] == NOTE and insert.params["business_id"] == BID


async def test_a_note_of_spaces_counts_as_no_note(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1, 1])
    out = await world.request(note="   ")
    assert out.note is None
    [insert] = world.statements("INSERT INTO call_requests")
    assert insert.params["note"] is None


async def test_free_plan_is_403_before_any_query(world):
    with pytest.raises(ApiError) as err:
        await world.request(active=FREE)
    assert (err.value.status, err.value.code) == (403, "not_in_plan")
    assert "Topmate" in err.value.detail
    assert world.alpha.calls == []


async def test_someone_elses_business_is_404_and_takes_nothing(world):
    world.alpha.answers.append(None)
    with pytest.raises(ApiError) as err:
        await world.request()
    assert err.value.status == 404
    assert world.statements("MERGE") == [] and world.statements("INSERT") == []


async def test_used_up_on_a_one_time_plan_is_403_with_the_topmate_hint(world):
    world.alpha.answers.extend([BUSINESS_ROW, 0])  # the call could not be taken
    with pytest.raises(ApiError) as err:
        await world.request()
    assert (err.value.status, err.value.code) == (403, "plan_used_up")
    assert "extra call on Topmate" in err.value.detail
    assert world.statements("INSERT") == []


async def test_used_up_on_pro_is_429_until_next_month(world):
    world.alpha.answers.extend([BUSINESS_ROW, 0])
    with pytest.raises(ApiError) as err:
        await world.request(active=PRO_YEARLY)
    assert (err.value.status, err.value.code) == (429, "allowance_used")
    assert int(err.value.headers["Retry-After"]) > 0
    assert "extra call on Topmate" in err.value.detail


async def test_a_failed_save_gives_the_call_back(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1, RuntimeError("db down"), 1])
    with pytest.raises(RuntimeError):
        await world.request()
    [give_back] = world.statements("UPDATE allowance_usage")
    assert give_back.params == {"user_id": "user_abc", "kind": "call", "period_start": PERIOD}


async def test_the_log_never_holds_the_note(world, caplog):
    world.alpha.answers.extend([BUSINESS_ROW, 1, 1])
    with caplog.at_level(logging.INFO):
        await world.request()
    assert "call requested" in caplog.text
    assert NOTE not in caplog.text and "kulhad" not in caplog.text.lower()


# --- listing and cancelling --------------------------------------------------------------------


async def test_the_list_is_the_businesss_newest_first(world):
    world.alpha.answers.extend([BUSINESS_ROW, [_request_row()]])
    [out] = await service.requests_of(world.databases, ME, BID)
    assert (out.request_id, out.status) == (RID, "requested")
    [query] = world.statements("SELECT request_id")
    assert "ORDER BY created_at DESC" in query.sql and query.params["limit"] == 20


async def test_cancel_closes_the_request_and_gives_the_call_back(world):
    world.alpha.answers.extend([BUSINESS_ROW, _request_row(), 1, 1])
    out = await world.cancel()
    assert (out.status, out.closed_at) == ("cancelled", WHEN)
    [close] = world.statements("UPDATE call_requests")
    assert "status = 'requested'" in close.sql  # only an open request can be cancelled
    [give_back] = world.statements("UPDATE allowance_usage")
    assert give_back.params == {"user_id": "user_abc", "kind": "call", "period_start": PERIOD}


async def test_a_closed_request_is_409_and_gives_nothing_back(world):
    world.alpha.answers.extend([BUSINESS_ROW, _request_row(status="done"), 0])
    with pytest.raises(ApiError) as err:
        await world.cancel()
    assert (err.value.status, err.value.code) == (409, "call_closed")
    assert world.statements("UPDATE allowance_usage") == []


async def test_an_unknown_request_is_404(world):
    world.alpha.answers.extend([BUSINESS_ROW, None])
    with pytest.raises(ApiError) as err:
        await world.cancel()
    assert err.value.status == 404
    assert world.statements("UPDATE") == []


async def test_cancel_on_someone_elses_business_is_404(world):
    world.alpha.answers.append(None)
    with pytest.raises(ApiError) as err:
        await world.cancel()
    assert err.value.status == 404
    assert world.statements("UPDATE") == []


async def test_every_call_requests_statement_is_keyed_by_the_business(world):
    world.alpha.answers.extend([BUSINESS_ROW, 1, 1])
    await world.request()
    world.alpha.answers.extend([BUSINESS_ROW, [_request_row()]])
    await service.requests_of(world.databases, ME, BID)
    world.alpha.answers.extend([BUSINESS_ROW, _request_row(), 1, 1])
    await world.cancel()
    statements = [c for c in world.alpha.calls if "call_requests" in c.sql]
    assert len(statements) == 4
    for call in statements:
        assert "business_id = :business_id" in call.sql or "VALUES" in call.sql
        assert call.params["business_id"] == BID
    assert not any(c.sql.startswith("DELETE") for c in world.alpha.calls)


# --- the endpoints -----------------------------------------------------------------------------


def _app(world, active=STARTER, **settings):
    app = create_app(Settings(_env_file=None, app_env="production", **settings))
    app.dependency_overrides[get_databases] = lambda: world.databases
    app.dependency_overrides[get_counters] = lambda: world.counters
    app.dependency_overrides[active_plan] = lambda: active
    return app


@pytest.fixture
def client(world) -> TestClient:
    return TestClient(_app(world), headers=auth_header())


def test_get_page_over_http(world):
    client = TestClient(_app(world, consultant_email="calls@example.com"), headers=auth_header())
    world.alpha.answers.extend([CONSENTED, None])
    response = client.get("/api/consultant")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"contact", "calls_in_plan", "calls_left", "refills_at",
                         "extra_call_inr", "extra_call_promo_inr"}
    assert body["contact"] == {"phone": None, "email": "calls@example.com", "topmate_url": None}
    assert (body["calls_in_plan"], body["calls_left"]) == (1, 1)


def test_post_request_over_http(client, world):
    world.alpha.answers.extend([CONSENTED, BUSINESS_ROW, 1, 1])
    response = client.post(URL, json={"note": NOTE})
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"request_id", "business_id", "note", "status", "created_at",
                         "closed_at"}  # nothing else is sent
    assert body["status"] == "requested"


def test_list_and_cancel_over_http(client, world):
    world.alpha.answers.extend([CONSENTED, BUSINESS_ROW, [_request_row()]])
    assert client.get(URL).json()[0]["request_id"] == RID
    world.alpha.answers.extend([CONSENTED, BUSINESS_ROW, _request_row(), 1, 1])
    response = client.post(f"{URL}/{RID}/cancel", json={})
    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


def test_free_plan_is_403_over_http(world):
    client = TestClient(_app(world, active=FREE), headers=auth_header())
    world.alpha.answers.append(CONSENTED)
    response = client.post(URL, json={})
    assert response.status_code == 403
    assert response.json()["code"] == "not_in_plan"


def test_someone_elses_business_is_404_over_http(client, world):
    world.alpha.answers.extend([CONSENTED, None])
    assert client.post(URL, json={}).status_code == 404
    world.alpha.answers.extend([CONSENTED, None])
    assert client.get(URL).status_code == 404
    world.alpha.answers.extend([CONSENTED, None])
    assert client.post(f"{URL}/{RID}/cancel", json={}).status_code == 404


@pytest.mark.parametrize("body", [
    {"note": "x" * 501},
    {"note": 5},
    {"note": NOTE, "user_id": "user_other"},  # unknown fields are refused, not ignored
    {"note": NOTE, "status": "done"},
])
def test_bad_bodies_are_422_and_not_echoed(client, world, body):
    world.alpha.answers.append(CONSENTED)
    response = client.post(URL, json=body)
    assert response.status_code == 422
    assert "x" * 50 not in response.text and "user_other" not in response.text
    assert not any("call_requests" in c.sql for c in world.alpha.calls)


@pytest.mark.parametrize("path", [
    f"/api/businesses/{BID.upper()}/call-requests",
    "/api/businesses/not-an-id/call-requests",
    f"{URL}/{RID.upper()}/cancel",
    f"{URL}/{'c' * 31}/cancel",
])
def test_bad_ids_are_422(client, world, path):
    world.alpha.answers.append(CONSENTED)
    assert client.post(path, json={}).status_code == 422


def test_sign_in_is_needed(world):
    client = TestClient(_app(world))
    assert client.get("/api/consultant").status_code == 401
    assert client.get(URL).status_code == 401
    assert client.post(URL, json={}).status_code == 401
    assert client.post(f"{URL}/{RID}/cancel", json={}).status_code == 401


def test_consent_is_needed(client, world):
    world.alpha.answers.append(None)  # no consent record
    assert client.post(URL, json={}).status_code == 403
    assert not any("call_requests" in c.sql for c in world.alpha.calls)
