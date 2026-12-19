"""Quotas: the only entry point other features may call.

The boardroom calls reserve() before running a board session (or deep research, or a quick
task) and refund() if it then fails on our side. Two checks, both per founder:
1. The plan's allowance for the period, counted in Alpha (durable: it is what the founder paid
   for). Free: 3 board sessions a week (Monday to Sunday India time) and 3 quick tasks a day.
2. Fair use per day, counted in Redis (short-lived): stops scripts and resold accounts.
Tokens come with billing (docs/ANSWERS.md, row 47).
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone

from app.core.db import Databases
from app.core.ports import Counters, CountersUnavailableError, Database
from app.core.security import ApiError
from app.features.plans import service as plans
from app.features.plans.models import Plan, Refill
from app.features.quotas import repository
from app.features.quotas.models import AllowanceOut, FairUseOut, Kind, Reservation, UsageOut
from app.features.users.service import CurrentUser

__all__ = ["Kind", "Reservation", "UsageOut", "refund", "reserve", "usage"]

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
_FAIR_USE_KEEP_S = 2 * 24 * 3600  # a day's counter is kept 2 days, then Redis drops it


def _limit(plan: Plan, kind: Kind) -> int | None:
    """The plan's allowance for one kind. None means no fixed limit (fair use only)."""
    if kind is Kind.BOARD_SESSION:
        return plan.board_sessions
    if kind is Kind.DEEP_RESEARCH:
        return plan.deep_research
    return plan.quick_tasks


def _fair_use_limit(kind: Kind, fair_sessions: int, fair_tasks: int) -> int | None:
    if kind is Kind.BOARD_SESSION:
        return fair_sessions
    if kind is Kind.QUICK_TASK:
        return fair_tasks
    return None  # deep research is already limited by the plan


def week_start(now: datetime) -> date:
    """Monday of this week, India time."""
    today = now.astimezone(IST).date()
    return today - timedelta(days=today.weekday())


def next_refill(now: datetime) -> datetime:
    """Next Monday 00:00 India time."""
    return datetime.combine(week_start(now) + timedelta(days=7), time(0, 0), tzinfo=IST)


def _refill(plan: Plan, kind: Kind) -> Refill:
    """Quick tasks have their own schedule (Free: per day); everything else follows the plan."""
    if kind is Kind.QUICK_TASK:
        return plan.quick_tasks_refill
    return plan.refill


def _period(plan: Plan, kind: Kind, now: datetime) -> tuple[date, datetime]:
    """When the current allowance period for `kind` started, and when the next one starts."""
    refill = _refill(plan, kind)
    if refill is Refill.DAILY:
        return now.astimezone(IST).date(), _midnight_ist(now)
    if refill is Refill.WEEKLY:
        return week_start(now), next_refill(now)
    # One-time packs start at purchase and monthly plans on the billing date: both come with
    # billing. Until then everyone is on Free, so this can't be reached.
    raise RuntimeError(f"Allowance periods for the {plan.name} plan need billing data.")


def _seconds_until(moment: datetime, now: datetime) -> str:
    return str(max(1, int((moment - now).total_seconds())))


def _midnight_ist(now: datetime) -> datetime:
    return datetime.combine(now.astimezone(IST).date() + timedelta(days=1), time(0, 0), tzinfo=IST)


async def reserve(
    databases: Databases,
    counters: Counters,
    user: CurrentUser,
    kind: Kind,
    fair_sessions: int,
    fair_tasks: int,
    now: datetime | None = None,
) -> Reservation:
    """Take one unit of `kind` for this founder, or refuse with 403 or 429."""
    now = now or datetime.now(UTC)
    plan = plans.current_plan(user.user_id)
    limit = _limit(plan, kind)
    if limit == 0:
        raise ApiError(403, "not_in_plan", "Your plan does not include this.")

    alpha = databases.get("alpha")
    period: date | None = None
    if limit is not None:
        period, refills_at = _period(plan, kind, now)
        if not await repository.use_one(alpha, user.user_id, kind.value, period, limit):
            retry = {"Retry-After": _seconds_until(refills_at, now)}
            raise ApiError(429, "allowance_used", "You have used all of this for now.", retry)

    fair_limit = _fair_use_limit(kind, fair_sessions, fair_tasks)
    fair_key = None
    if fair_limit is not None:
        today = now.astimezone(IST).date().isoformat()
        fair_key = f"fair:{kind.value}:{user.user_id}:{today}"
        try:
            count = await counters.add_one(fair_key, _FAIR_USE_KEEP_S)
        except CountersUnavailableError:
            await _give_back(alpha, user.user_id, kind, period)  # nothing may stay taken
            raise
        if count > fair_limit:
            await counters.take_one_back(fair_key)
            await _give_back(alpha, user.user_id, kind, period)
            retry = {"Retry-After": _seconds_until(_midnight_ist(now), now)}
            raise ApiError(429, "fair_use", "Daily fair-use limit reached. Try tomorrow.", retry)

    return Reservation(user_id=user.user_id, kind=kind, period_start=period, fair_use_key=fair_key)


async def refund(databases: Databases, counters: Counters, reservation: Reservation) -> None:
    """Give a unit back when the request failed on our side (a model error, a broken answer)."""
    alpha = databases.get("alpha")
    await _give_back(alpha, reservation.user_id, reservation.kind, reservation.period_start)
    if reservation.fair_use_key is not None:
        await counters.take_one_back(reservation.fair_use_key)


def _start(period: tuple[date, datetime] | None) -> date | None:
    return None if period is None else period[0]


async def _give_back(alpha: Database, user_id: str, kind: Kind, period: date | None) -> None:
    if period is not None:
        await repository.give_back(alpha, user_id, kind.value, period)


async def usage(
    databases: Databases,
    counters: Counters,
    user: CurrentUser,
    fair_sessions: int,
    fair_tasks: int,
    now: datetime | None = None,
) -> UsageOut:
    """What the founder has used and has left this period, and their fair use today."""
    now = now or datetime.now(UTC)
    plan = plans.current_plan(user.user_id)
    # Each kind's current period (None when the plan has no fixed limit for it).
    periods: dict[Kind, tuple[date, datetime] | None] = {}
    for kind in Kind:
        periods[kind] = None if _limit(plan, kind) is None else _period(plan, kind, now)

    rows = await repository.used_in_periods(
        databases.get("alpha"),
        user.user_id,
        board_session_start=_start(periods[Kind.BOARD_SESSION]),
        deep_research_start=_start(periods[Kind.DEEP_RESEARCH]),
        quick_task_start=_start(periods[Kind.QUICK_TASK]),
    )
    used_by_kind = {row["kind"]: int(row["used"]) for row in rows}

    allowances = []
    for kind in Kind:
        limit = _limit(plan, kind)
        used = used_by_kind.get(kind.value, 0)
        period = periods[kind]
        allowances.append(
            AllowanceOut(
                kind=kind,
                limit=limit,
                used=used,
                left=None if limit is None else max(0, limit - used),
                refills_at=period[1] if limit and period is not None else None,
            )
        )

    today = now.astimezone(IST).date().isoformat()
    fair_use = []
    for kind in Kind:
        fair_limit = _fair_use_limit(kind, fair_sessions, fair_tasks)
        if fair_limit is not None:
            used_today = await counters.get(f"fair:{kind.value}:{user.user_id}:{today}")
            fair_use.append(FairUseOut(kind=kind, limit_per_day=fair_limit, used_today=used_today))
    return UsageOut(plan=plan.id, allowances=allowances, fair_use=fair_use)
