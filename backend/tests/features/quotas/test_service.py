"""quotas service, with a fake Alpha database and fake counters."""

from datetime import UTC, date, datetime

import pytest

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases, DuplicateRowError
from app.core.ports import CountersUnavailableError
from app.core.security import ApiError
from app.features.plans.service import get_plan
from app.features.quotas import service
from app.features.quotas.service import Kind
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
# Thursday 3 Dec 2026, 22:00 UTC = Friday 4 Dec, 03:30 in India.
NOW = datetime(2026, 12, 3, 22, 0, tzinfo=UTC)
MONDAY = date(2026, 11, 30)
TODAY_IST = date(2026, 12, 4)
TO_MIDNIGHT_IST_S = 20 * 3600 + 30 * 60  # Friday 03:30 to Saturday 00:00 India time


def _reserve(alpha, counters, kind=Kind.BOARD_SESSION, fair_sessions=10):
    return service.reserve(
        Databases({"alpha": alpha}), counters, ME, kind, fair_sessions, 30, now=NOW
    )


# --- weeks, India time ------------------------------------------------------------------------


def test_week_starts_on_monday_india_time():
    assert service.week_start(NOW) == MONDAY
    # Sunday 23:00 UTC is already Monday 04:30 in India: a new week.
    assert service.week_start(datetime(2026, 12, 6, 23, 0, tzinfo=UTC)) == date(2026, 12, 7)


def test_next_refill_is_next_monday_midnight_india_time():
    refill = service.next_refill(NOW)
    assert refill.isoformat() == "2026-12-07T00:00:00+05:30"


def test_paid_plan_periods_wait_for_billing():
    for plan_id in ("starter", "growth", "pro_monthly"):
        for kind in Kind:
            with pytest.raises(RuntimeError, match="billing"):
                service._period(get_plan(plan_id), kind, NOW)


def test_free_periods_sessions_weekly_quick_tasks_daily():
    free = get_plan("free")
    start, refills_at = service._period(free, Kind.BOARD_SESSION, NOW)
    assert (start, refills_at.isoformat()) == (MONDAY, "2026-12-07T00:00:00+05:30")
    start, refills_at = service._period(free, Kind.QUICK_TASK, NOW)
    assert (start, refills_at.isoformat()) == (TODAY_IST, "2026-12-05T00:00:00+05:30")


# --- reserve ----------------------------------------------------------------------------------


async def test_reserve_counts_in_alpha_and_redis():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append(1)  # the MERGE added one

    reservation = await _reserve(alpha, counters)

    call = alpha.calls[0]
    assert call.sql.startswith("MERGE INTO allowance_usage")
    assert call.params == {
        "user_id": "user_abc", "kind": "board_session", "period_start": MONDAY, "limit": 3
    }
    assert reservation.period_start == MONDAY
    assert reservation.fair_use_key == "fair:board_session:user_abc:2026-12-04"
    assert counters.values[reservation.fair_use_key] == 1


async def test_week_used_up_is_429_with_retry_after():
    alpha = FakeDatabase()
    alpha.answers.append(0)  # the MERGE changed nothing: limit reached
    with pytest.raises(ApiError) as error:
        await _reserve(alpha, FakeCounters())
    assert (error.value.status, error.value.code) == (429, "allowance_used")
    # Friday 03:30 to Monday 00:00 India time: 2 days 20 hours 30 minutes.
    assert int(error.value.headers["Retry-After"]) == 2 * 86400 + 20 * 3600 + 30 * 60


async def test_free_plan_has_no_deep_research():
    alpha = FakeDatabase()
    with pytest.raises(ApiError) as error:
        await _reserve(alpha, FakeCounters(), kind=Kind.DEEP_RESEARCH)
    assert (error.value.status, error.value.code) == (403, "not_in_plan")
    assert alpha.calls == []


async def test_free_quick_tasks_are_three_a_day():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append(1)

    reservation = await _reserve(alpha, counters, kind=Kind.QUICK_TASK)

    assert alpha.calls[0].params == {
        "user_id": "user_abc", "kind": "quick_task", "period_start": TODAY_IST, "limit": 3
    }
    assert reservation.period_start == TODAY_IST
    assert reservation.fair_use_key == "fair:quick_task:user_abc:2026-12-04"


async def test_quick_tasks_used_up_wait_until_midnight_india_time():
    alpha = FakeDatabase()
    alpha.answers.append(0)  # the MERGE changed nothing: 3 already used today
    with pytest.raises(ApiError) as error:
        await _reserve(alpha, FakeCounters(), kind=Kind.QUICK_TASK)
    assert (error.value.status, error.value.code) == (429, "allowance_used")
    assert int(error.value.headers["Retry-After"]) == TO_MIDNIGHT_IST_S


async def test_two_first_requests_at_once_retry_once():
    alpha = FakeDatabase()
    alpha.answers.extend([DuplicateRowError("alpha"), 1])
    await _reserve(alpha, FakeCounters())
    assert [c.method for c in alpha.calls] == ["execute", "execute"]


async def test_fair_use_over_the_daily_limit_gives_everything_back():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.extend([1, 1])  # MERGE, then the give-back UPDATE
    key = "fair:board_session:user_abc:2026-12-04"
    counters.values[key] = 1  # already one session today; the limit below is 1

    with pytest.raises(ApiError) as error:
        await _reserve(alpha, counters, fair_sessions=1)

    assert (error.value.status, error.value.code) == (429, "fair_use")
    assert counters.values[key] == 1  # taken back
    assert alpha.calls[1].sql.startswith("UPDATE allowance_usage SET used = used - 1")
    assert int(error.value.headers["Retry-After"]) == TO_MIDNIGHT_IST_S


async def test_redis_down_gives_the_plan_unit_back_and_is_503():
    alpha = FakeDatabase()
    alpha.answers.extend([1, 1])
    with pytest.raises(CountersUnavailableError):
        await _reserve(alpha, FakeCounters(available=False))
    assert alpha.calls[1].sql.startswith("UPDATE allowance_usage SET used = used - 1")


async def test_refund():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append(1)
    reservation = await _reserve(alpha, counters)

    await service.refund(Databases({"alpha": alpha}), counters, reservation)

    give_back = alpha.calls[-1]
    assert give_back.params == {
        "user_id": "user_abc", "kind": "board_session", "period_start": MONDAY
    }
    assert "used > 0" in give_back.sql  # never below zero
    assert counters.values[reservation.fair_use_key] == 0


# --- usage ------------------------------------------------------------------------------------


async def test_usage():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append([
        {"kind": "board_session", "used": 2},
        {"kind": "quick_task", "used": 1},
    ])
    counters.values["fair:board_session:user_abc:2026-12-04"] = 2

    result = await service.usage(Databases({"alpha": alpha}), counters, ME, 10, 30, now=NOW)

    assert result.plan == "free"
    board, deep, quick = result.allowances
    assert (board.kind, board.limit, board.used, board.left) == ("board_session", 3, 2, 1)
    assert board.refills_at.isoformat() == "2026-12-07T00:00:00+05:30"
    assert deep.refills_at is None  # no deep research on Free
    assert (quick.kind, quick.limit, quick.used, quick.left) == ("quick_task", 3, 1, 2)
    assert quick.refills_at.isoformat() == "2026-12-05T00:00:00+05:30"
    assert [(f.kind, f.limit_per_day, f.used_today) for f in result.fair_use] == [
        ("board_session", 10, 2),
        ("quick_task", 30, 0),
    ]
    # One round trip; each kind matched with its own period.
    assert len(alpha.calls) == 1
    assert alpha.calls[0].params == {
        "user_id": "user_abc",
        "board_session_start": MONDAY,
        "deep_research_start": MONDAY,
        "quick_task_start": TODAY_IST,
        "limit": 10,
    }


async def test_usage_with_unlimited_quick_tasks(monkeypatch):
    pro = get_plan("pro_monthly")
    monkeypatch.setattr(service.plans, "current_plan", lambda user_id: pro)
    monthly = (MONDAY, datetime(2027, 1, 1, tzinfo=UTC))  # stands in for billing dates
    monkeypatch.setattr(service, "_period", lambda plan, kind, now: monthly)
    alpha = FakeDatabase()
    result = await service.usage(Databases({"alpha": alpha}), FakeCounters(), ME, 10, 30, now=NOW)
    quick = result.allowances[2]
    assert (quick.limit, quick.left, quick.refills_at) == (None, None, None)
    assert alpha.calls[0].params["quick_task_start"] is None  # matches no row
