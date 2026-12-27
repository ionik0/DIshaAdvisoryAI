"""consultant: the admin Calls queue (ANSWERS 129-130), with fakes only. Mark done keeps the call
used; cancel gives it back once; closing touches one row by request_id and business_id."""

from datetime import UTC, datetime

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.core.security import ApiError
from app.features.businesses import service as businesses
from app.features.consultant import service
from app.features.quotas import service as quotas
from app.features.quotas.service import Kind, Reservation

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=UTC)
ASKED = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
PERIOD = datetime(2026, 12, 24, 9, 0)
BID = "b" * 32
RID = "c" * 32


def _row(status="requested", user_id="user_abc"):
    return {"request_id": RID, "business_id": BID, "user_id": user_id,
            "note": "SAMPLE pricing for my kulhad chai stall", "status": status,
            "period_start": PERIOD, "created_at": ASKED, "closed_at": None}


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


def _dbs(alpha):
    return Databases({"alpha": alpha})


def _updates(alpha, table):
    return [c for c in alpha.calls if c.sql.startswith(f"UPDATE {table}")]


# --- the queue ----------------------------------------------------------------------------------


async def test_open_requests_come_oldest_first(alpha):
    alpha.answers.append([_row()])
    [call] = await service.admin_queue(_dbs(alpha), closed=False, offset=40, limit=21)
    assert (call.request_id, call.user_id, call.status) == (RID, "user_abc", "requested")
    [query] = alpha.calls
    assert "status = 'requested'" in query.sql and "ORDER BY created_at, request_id" in query.sql
    assert query.params == {"offset": 40, "limit": 21}
    assert "period_start" not in query.sql  # the queue doesn't need it


async def test_closed_requests_come_most_recent_first(alpha):
    alpha.answers.append([])
    await service.admin_queue(_dbs(alpha), closed=True, offset=0, limit=21)
    [query] = alpha.calls
    assert "status IN ('done', 'cancelled')" in query.sql
    assert "ORDER BY closed_at DESC" in query.sql


async def test_count_open(alpha):
    alpha.answers.append({"n": 3})
    assert await service.count_open(_dbs(alpha)) == 3


# --- mark done ----------------------------------------------------------------------------------


async def test_mark_done_closes_one_row_and_keeps_the_call_used(alpha):
    alpha.answers.extend([_row(), 1])
    call = await service.admin_mark_done(_dbs(alpha), RID, now=NOW)
    assert (call.status, call.closed_at) == ("done", NOW)
    [update] = _updates(alpha, "call_requests")
    assert "AND business_id = :business_id AND status = 'requested'" in update.sql
    assert update.params == {"request_id": RID, "business_id": BID, "now": NOW}
    assert _updates(alpha, "allowance_usage") == []  # nothing given back


async def test_mark_done_twice_is_409(alpha):
    alpha.answers.extend([_row("done"), 0])
    with pytest.raises(ApiError) as err:
        await service.admin_mark_done(_dbs(alpha), RID, now=NOW)
    assert (err.value.status, err.value.code) == (409, "call_closed")


async def test_an_unknown_request_is_404(alpha):
    alpha.answers.append(None)
    with pytest.raises(ApiError) as err:
        await service.admin_mark_done(_dbs(alpha), RID, now=NOW)
    assert err.value.status == 404
    assert len(alpha.calls) == 1  # nothing written


# --- cancel -------------------------------------------------------------------------------------


async def test_cancel_gives_the_call_back_to_its_period(alpha):
    alpha.answers.extend([_row(), 1, 1])
    call = await service.admin_cancel(_dbs(alpha), RID, now=NOW)
    assert (call.status, call.closed_at) == ("cancelled", NOW)
    [close] = _updates(alpha, "call_requests")
    assert "status = 'cancelled'" in close.sql and "status = 'requested'" in close.sql
    assert close.params["business_id"] == BID
    [given] = _updates(alpha, "allowance_usage")
    assert given.params == {"user_id": "user_abc", "kind": "call", "period_start": PERIOD}
    # The status changes before the call is given back.
    assert alpha.calls.index(close) < alpha.calls.index(given)


async def test_cancel_of_a_closed_request_gives_nothing_back(alpha):
    alpha.answers.extend([_row("cancelled"), 0])
    with pytest.raises(ApiError) as err:
        await service.admin_cancel(_dbs(alpha), RID, now=NOW)
    assert err.value.status == 409
    assert _updates(alpha, "allowance_usage") == []


async def test_cancel_after_the_account_was_removed_gives_nothing_back(alpha):
    alpha.answers.extend([_row(user_id=None), 1])
    call = await service.admin_cancel(_dbs(alpha), RID, now=NOW)
    assert call.status == "cancelled"
    assert _updates(alpha, "allowance_usage") == []


# --- helpers used by the queue ------------------------------------------------------------------


async def test_give_back_refuses_a_unit_with_a_fair_use_counter(alpha):
    taken = Reservation(user_id="user_abc", kind=Kind.BOARD_SESSION, period_start=PERIOD,
                        fair_use_key="fair:user_abc:2026-12-24")
    with pytest.raises(ValueError):
        await quotas.give_back(_dbs(alpha), taken)
    assert alpha.calls == []


async def test_business_names_by_id_bind_each_id(alpha):
    alpha.answers.append([{"business_id": BID, "name": "SAMPLE Chai Co"}])
    names = await businesses.names_by_id(_dbs(alpha), [BID, BID, "d" * 32])
    assert names == {BID: "SAMPLE Chai Co"}
    [query] = alpha.calls
    assert query.params["b0"] == BID and query.params["b1"] == "d" * 32  # repeats dropped
    assert query.params["b2"] is None and query.params["limit"] == 20
    assert BID not in query.sql  # bound, never joined into the SQL text


async def test_business_names_need_no_query_for_no_ids(alpha):
    assert await businesses.names_by_id(_dbs(alpha), []) == {}
    assert alpha.calls == []
