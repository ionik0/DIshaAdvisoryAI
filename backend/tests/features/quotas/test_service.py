"""quotas service, with a fake Alpha database and fake counters."""

from datetime import UTC, date, datetime, timedelta

import pytest

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases, DuplicateRowError
from app.core.ports import CountersUnavailableError
from app.core.security import ApiError
from app.features.billing.service import FREE, ActivePlan
from app.features.plans.service import TokenType, get_plan
from app.features.quotas import service
from app.features.quotas.repository import Used
from app.features.quotas.service import Kind
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
# Thursday 3 Dec 2026, 22:00 UTC = Friday 4 Dec, 03:30 in India.
NOW = datetime(2026, 12, 3, 22, 0, tzinfo=UTC)
MONDAY = date(2026, 11, 30)
TO_MIDNIGHT_IST_S = 20 * 3600 + 30 * 60  # Friday 03:30 to Saturday 00:00 India time
BOUGHT = datetime(2026, 12, 2, 14, 5, 9, tzinfo=UTC)
STARTER = ActivePlan(plan=get_plan("starter"), started_at=BOUGHT,
                     ends_at=BOUGHT + timedelta(days=90))

# Pro yearly bought on 2 Oct 2026; on NOW (3 Dec) it is in its third month, which began 2 Dec.
YEARLY_BOUGHT = datetime(2026, 10, 2, 14, 5, 9, tzinfo=UTC)
PRO_YEARLY = ActivePlan(plan=get_plan("pro_yearly"), started_at=YEARLY_BOUGHT,
                        ends_at=YEARLY_BOUGHT + timedelta(days=396))
YEARLY_THIS_MONTH = datetime(2026, 12, 2, 14, 5, 9)
YEARLY_LAST_MONTH = datetime(2026, 11, 2, 14, 5, 9)

# Pro monthly: this paid month began 2 Dec; the month before began 2 Nov.
MONTH_ENDS = datetime(2027, 1, 2, 14, 5, 9, tzinfo=UTC)
PRO_MONTHLY = ActivePlan(plan=get_plan("pro_monthly"), started_at=BOUGHT, ends_at=MONTH_ENDS)
LAST_MONTH_PAID = datetime(2026, 11, 2, 14, 5, 9)  # as the database returns it (UTC, no zone)


def _reserve(alpha, counters, kind=Kind.BOARD_SESSION, fair_sessions=10, active=FREE):
    return service.reserve(
        Databases({"alpha": alpha}), counters, ME, active, kind, fair_sessions, now=NOW
    )


# --- weeks, India time ------------------------------------------------------------------------


def test_week_starts_on_monday_india_time():
    assert service.week_start(NOW) == MONDAY
    # Sunday 23:00 UTC is already Monday 04:30 in India: a new week.
    assert service.week_start(datetime(2026, 12, 6, 23, 0, tzinfo=UTC)) == date(2026, 12, 7)


def test_next_refill_is_next_monday_midnight_india_time():
    refill = service.next_refill(NOW)
    assert refill.isoformat() == "2026-12-07T00:00:00+05:30"


def test_pro_monthly_has_one_period_per_paid_month():
    period = (datetime(2026, 12, 2, 14, 5, 9), MONTH_ENDS)
    assert service._period(PRO_MONTHLY, NOW) == period
    # The month is over but the next one isn't paid yet: no refill.
    assert service._period(PRO_MONTHLY, MONTH_ENDS + timedelta(days=2)) == period


@pytest.mark.parametrize(
    ("now", "start", "refill"),
    [
        ((2027, 1, 31, 10), (2027, 1, 31, 10), (2027, 2, 28, 10)),  # the moment of purchase
        ((2027, 2, 28, 9), (2027, 1, 31, 10), (2027, 2, 28, 10)),
        ((2027, 2, 28, 10), (2027, 2, 28, 10), (2027, 3, 31, 10)),  # back to the 31st
        ((2028, 2, 28, 0), (2028, 1, 31, 10), (2028, 2, 29, 10)),  # month 13
    ],
)
def test_pro_yearly_refills_every_month_on_the_same_day(now, start, refill):
    bought = datetime(2027, 1, 31, 10, tzinfo=UTC)
    pro = ActivePlan(plan=get_plan("pro_yearly"), started_at=bought)
    assert service._period(pro, datetime(*now, tzinfo=UTC)) == (
        datetime(*start), datetime(*refill, tzinfo=UTC)
    )


def test_a_paid_plan_without_a_start_is_a_bug():
    with pytest.raises(RuntimeError, match="billing"):
        service._period(ActivePlan(plan=get_plan("starter")), NOW)


def test_one_time_plans_have_one_period_from_the_moment_of_purchase():
    # The time is kept, so a second plan bought the same day gets its own allowance.
    assert service._period(STARTER, NOW) == (datetime(2026, 12, 2, 14, 5, 9), None)


def test_free_sessions_refill_weekly():
    start, refills_at = service._period(FREE, NOW)
    assert (start, refills_at.isoformat()) == (MONDAY, "2026-12-07T00:00:00+05:30")


def test_quick_tasks_are_gone():
    # Removed with Quick questions (docs/ANSWERS.md, row 142).
    assert [kind.value for kind in Kind] == ["board_session", "deep_research", "call"]


# --- tokens -----------------------------------------------------------------------------------


def _reserve_token(alpha, counters, fair_sessions=10, active=FREE):
    return service.reserve(
        Databases({"alpha": alpha}), counters, ME, active, Kind.BOARD_SESSION, fair_sessions,
        token=TokenType.STARTER_BOARD, now=NOW,
    )


async def test_a_token_is_used_instead_of_the_plan():
    alpha = FakeDatabase()
    alpha.answers.append({"order_id": "o" * 32})
    reservation = await _reserve_token(alpha, FakeCounters())
    assert (reservation.token_order_id, reservation.period_start) == ("o" * 32, None)
    assert not any(c.sql.startswith("MERGE") for c in alpha.calls)  # the plan is untouched
    assert alpha.calls[0].params["plan"] == "starter"


async def test_a_token_on_pro_is_never_a_standard_session():
    alpha = FakeDatabase()
    alpha.answers.append({"order_id": "o" * 32})
    reservation = await _reserve_token(alpha, FakeCounters(), active=PRO_YEARLY)
    assert reservation.standard is False
    # Only the token: no allowance or carry-over reads.
    assert not any("allowance_usage" in c.sql or "paid_at < :started_at" in c.sql
                   for c in alpha.calls)


async def test_no_token_left_is_403():
    alpha, counters = FakeDatabase(), FakeCounters()
    with pytest.raises(ApiError) as error:
        await _reserve_token(alpha, counters)
    assert (error.value.status, error.value.code) == (403, "no_token")


async def test_a_failed_session_gives_the_token_back():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append({"order_id": "o" * 32})
    reservation = await _reserve_token(alpha, counters)
    await service.refund(Databases({"alpha": alpha}), counters, reservation)
    last = alpha.calls[-1]
    assert "tokens_used = tokens_used - 1" in last.sql
    assert last.params == {"order_id": "o" * 32, "user_id": "user_abc"}


async def test_fair_use_also_counts_token_sessions_and_gives_the_token_back():
    alpha = FakeDatabase()
    alpha.answers.append({"order_id": "o" * 32})
    with pytest.raises(ApiError) as error:
        await _reserve_token(alpha, FakeCounters(), fair_sessions=0)
    assert error.value.code == "fair_use"
    assert "tokens_used = tokens_used - 1" in alpha.calls[-1].sql


# --- reserve ----------------------------------------------------------------------------------


async def test_reserve_counts_in_alpha_and_redis():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append(1)  # the MERGE added one

    reservation = await _reserve(alpha, counters)

    assert len(alpha.calls) == 1  # Free has no carry-over: no extra read
    call = alpha.calls[0]
    assert call.sql.startswith("MERGE INTO allowance_usage")
    assert call.params == {
        "user_id": "user_abc", "kind": "board_session", "period_start": MONDAY, "limit": 3,
        "carried_in": 0,
    }
    assert reservation.period_start == MONDAY
    assert reservation.standard is False
    assert reservation.fair_use_key == "fair:board_session:user_abc:2026-12-04"
    assert counters.values[reservation.fair_use_key] == 1


async def test_the_limit_counts_what_the_row_carried_in():
    # The MERGE compares used with the limit plus the row's own carried_in, all in SQL.
    alpha = FakeDatabase()
    await _reserve(alpha, FakeCounters())
    assert "u.used < :limit + u.carried_in" in alpha.calls[0].sql
    assert "VALUES (s.user_id, s.kind, s.period_start, 1, :carried_in)" in alpha.calls[0].sql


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


async def test_deep_research_has_no_daily_fair_use_counter():
    alpha, counters = FakeDatabase(), FakeCounters()
    reservation = await _reserve(alpha, counters, kind=Kind.DEEP_RESEARCH, active=STARTER)
    assert alpha.calls[0].params["limit"] == 1  # Starter: one deep research
    assert reservation.fair_use_key is None
    assert counters.values == {}


async def test_starter_counts_seven_sessions_from_the_purchase():
    alpha = FakeDatabase()
    reservation = await _reserve(alpha, FakeCounters(), active=STARTER)
    assert alpha.calls[0].params == {
        "user_id": "user_abc", "kind": "board_session",
        "period_start": datetime(2026, 12, 2, 14, 5, 9), "limit": 7, "carried_in": 0,
    }
    assert reservation.period_start == datetime(2026, 12, 2, 14, 5, 9)  # time kept for refunds


async def test_a_used_up_one_time_plan_is_403_because_waiting_does_not_help():
    alpha = FakeDatabase()
    alpha.answers.append(0)
    with pytest.raises(ApiError) as error:
        await _reserve(alpha, FakeCounters(), active=STARTER)
    assert (error.value.status, error.value.code) == (403, "plan_used_up")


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


async def test_refund_can_keep_the_fair_use_count():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append(1)
    reservation = await _reserve(alpha, counters)

    await service.refund(Databases({"alpha": alpha}), counters, reservation, fair_use_too=False)

    assert alpha.calls[-1].sql.startswith("UPDATE allowance_usage SET used = used - 1")
    assert counters.values[reservation.fair_use_key] == 1  # still counted for today


# --- carry-over (Pro, docs/ANSWERS.md row 144) -------------------------------------------------


@pytest.mark.parametrize(
    ("previous", "expected"),
    [
        (None, 10),  # last month had no row: nothing used, so the full 10 carry over
        (Used(used=0, carried_in=0), 10),
        (Used(used=45, carried_in=0), 5),
        (Used(used=50, carried_in=0), 0),
        # Carried sessions are used first: 55 used of 50 + 10 means 45 of its own were used.
        (Used(used=55, carried_in=10), 5),
        # Unused carried sessions are not passed on again: still at most 10, never 12.
        (Used(used=8, carried_in=10), 10),
        (Used(used=60, carried_in=10), 0),
    ],
)
def test_carry_from(previous, expected):
    assert service.carry_from(previous, base=50, cap=10) == expected


def test_carry_from_never_goes_below_zero_or_above_the_cap():
    assert service.carry_from(Used(used=999, carried_in=0), base=50, cap=15) == 0
    assert service.carry_from(None, base=50, cap=15) == 15


async def test_pro_yearly_carries_last_months_unused_sessions_into_this_month():
    alpha = FakeDatabase()
    alpha.answers.append([{"which": "previous", "used": 45, "carried_in": 0}])  # no row yet
    alpha.answers.append(1)  # the MERGE inserts this month's row

    reservation = await _reserve(alpha, FakeCounters(), active=PRO_YEARLY)

    read, merge = alpha.calls
    assert read.params == {
        "user_id": "user_abc", "kind": "board_session",
        "current_start": YEARLY_THIS_MONTH, "previous_start": YEARLY_LAST_MONTH, "limit": 2,
    }
    assert merge.params["limit"] == 50
    assert merge.params["carried_in"] == 5  # 50 - 45, below the cap of 15
    assert merge.params["period_start"] == YEARLY_THIS_MONTH
    assert reservation.standard is False


async def test_pro_yearly_keeps_the_number_stored_when_the_month_began():
    alpha = FakeDatabase()
    alpha.answers.append([
        {"which": "current", "used": 3, "carried_in": 7},
        {"which": "previous", "used": 0, "carried_in": 0},  # would give 15; 7 was stored
    ])
    await _reserve(alpha, FakeCounters(), active=PRO_YEARLY)
    assert alpha.calls[1].params["carried_in"] == 7


async def test_pro_yearly_first_month_carries_nothing_and_reads_nothing_extra():
    first_month = ActivePlan(plan=get_plan("pro_yearly"), started_at=BOUGHT)
    alpha = FakeDatabase()
    await _reserve(alpha, FakeCounters(), active=first_month)
    assert len(alpha.calls) == 1  # the MERGE only
    assert alpha.calls[0].params["carried_in"] == 0


async def test_pro_monthly_carries_over_from_a_month_paid_without_a_gap():
    alpha = FakeDatabase()
    alpha.answers.append({"paid_at": LAST_MONTH_PAID, "plan_ends_at": datetime(2026, 12, 2)})
    alpha.answers.append([])  # neither month has a row: last month used nothing
    alpha.answers.append(1)

    await _reserve(alpha, FakeCounters(), active=PRO_MONTHLY)

    month_before, read, merge = alpha.calls
    assert "plan = :plan" in month_before.sql
    assert month_before.params == {
        "user_id": "user_abc", "plan": "pro_monthly",
        "started_at": datetime(2026, 12, 2, 14, 5, 9),
        # The month before may have ended up to 4 days (the autopay grace) before this one.
        "ended_after": datetime(2026, 11, 28, 14, 5, 9),
    }
    assert read.params["previous_start"] == LAST_MONTH_PAID
    assert merge.params["carried_in"] == 10  # the cap on Pro monthly


async def test_pro_monthly_after_a_gap_carries_nothing():
    alpha = FakeDatabase()
    alpha.answers.append(None)  # no month ran up to this one
    alpha.answers.append(1)
    await _reserve(alpha, FakeCounters(), active=PRO_MONTHLY)
    assert [c.method for c in alpha.calls] == ["fetch_one", "execute"]
    assert alpha.calls[1].params["carried_in"] == 0


# --- standard models after the premium sessions (Pro, docs/ANSWERS.md row 143) ---------------


async def test_pro_used_up_goes_on_with_standard_models():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append([{"which": "current", "used": 55, "carried_in": 5}])
    alpha.answers.append(0)  # the MERGE changed nothing: 50 + 5 used

    reservation = await _reserve(alpha, counters, active=PRO_YEARLY)

    assert reservation.standard is True
    assert reservation.period_start is None  # nothing was taken from the allowance
    # Fair use still counts a standard session.
    assert counters.values["fair:board_session:user_abc:2026-12-04"] == 1


async def test_a_standard_session_is_still_stopped_by_fair_use():
    alpha = FakeDatabase()
    alpha.answers.append([])
    alpha.answers.append(0)
    with pytest.raises(ApiError) as error:
        await _reserve(alpha, FakeCounters(), fair_sessions=0, active=PRO_YEARLY)
    assert error.value.code == "fair_use"
    # Nothing was taken from the allowance, so nothing is given back to it.
    assert not any(c.sql.startswith("UPDATE allowance_usage") for c in alpha.calls)


async def test_refunding_a_standard_session_gives_back_only_the_fair_use_count():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.extend([[], 0])
    reservation = await _reserve(alpha, counters, active=PRO_YEARLY)
    calls_before = len(alpha.calls)

    await service.refund(Databases({"alpha": alpha}), counters, reservation)

    assert len(alpha.calls) == calls_before  # no allowance row is touched
    assert counters.values[reservation.fair_use_key] == 0


async def test_deep_research_on_pro_does_not_go_on_with_standard_models():
    alpha = FakeDatabase()
    alpha.answers.append(0)
    with pytest.raises(ApiError) as error:
        await _reserve(alpha, FakeCounters(), kind=Kind.DEEP_RESEARCH, active=PRO_MONTHLY)
    assert (error.value.status, error.value.code) == (429, "allowance_used")


# --- allowance and usage ----------------------------------------------------------------------


async def test_usage():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append([{"kind": "board_session", "used": 2, "carried_in": 0}])
    counters.values["fair:board_session:user_abc:2026-12-04"] = 2

    result = await service.usage(Databases({"alpha": alpha}), counters, ME, FREE, 10, now=NOW)

    assert result.plan == "free"
    board, deep, call = result.allowances
    assert (board.kind, board.limit, board.used, board.left) == ("board_session", 3, 2, 1)
    assert board.refills_at.isoformat() == "2026-12-07T00:00:00+05:30"
    assert (board.carried_over, board.standard_after) == (0, False)
    assert (deep.limit, deep.refills_at) == (0, None)  # no deep research on Free
    # Free has no included consultant calls.
    assert (call.kind, call.limit, call.used, call.left, call.refills_at) == ("call", 0, 0, 0, None)
    assert [(f.kind, f.limit_per_day, f.used_today) for f in result.fair_use] == [
        ("board_session", 10, 2),
    ]
    assert len(alpha.calls) == 1  # one round trip
    assert alpha.calls[0].params == {"user_id": "user_abc", "period_start": MONDAY, "limit": 10}


async def test_usage_on_starter():
    alpha = FakeDatabase()
    alpha.answers.append([{"kind": "board_session", "used": 2, "carried_in": 0}])
    dbs = Databases({"alpha": alpha})
    result = await service.usage(dbs, FakeCounters(), ME, STARTER, 10, now=NOW)
    assert (result.plan, result.plan_ends_at) == ("starter", STARTER.ends_at)
    board = result.allowances[0]
    assert (board.limit, board.left, board.refills_at) == (7, 5, None)


async def test_usage_on_pro_shows_the_carry_over_and_what_comes_after():
    alpha = FakeDatabase()
    alpha.answers.append([{"kind": "deep_research", "used": 1, "carried_in": 0}])
    alpha.answers.append([{"which": "current", "used": 20, "carried_in": 8}])
    result = await service.usage(Databases({"alpha": alpha}), FakeCounters(), ME, PRO_YEARLY, 10,
                                 now=NOW)
    board, deep, call = result.allowances
    assert (board.limit, board.used, board.left, board.carried_over) == (58, 20, 38, 8)
    assert board.standard_after is True
    assert (deep.limit, deep.used, deep.standard_after) == (12, 1, False)
    assert (call.limit, call.left) == (2, 2)


async def test_allowance_before_the_months_first_session_shows_what_will_carry_over():
    alpha = FakeDatabase()
    alpha.answers.append([{"which": "previous", "used": 30, "carried_in": 0}])
    result = await service.allowance(Databases({"alpha": alpha}), ME, PRO_YEARLY,
                                     Kind.BOARD_SESSION, now=NOW)
    assert (result.limit, result.used, result.left, result.carried_over) == (65, 0, 65, 15)


async def test_allowance_for_something_not_in_the_plan_reads_nothing():
    alpha = FakeDatabase()
    result = await service.allowance(Databases({"alpha": alpha}), ME, FREE, Kind.CALL, now=NOW)
    assert (result.limit, result.left, result.refills_at) == (0, 0, None)
    assert alpha.calls == []
