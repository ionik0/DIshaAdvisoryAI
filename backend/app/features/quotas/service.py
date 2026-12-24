"""Quotas: the only entry point other features may call.

The boardroom calls reserve() before running a board session (or deep research, or a quick
task) and refund() if it then fails on our side. Two checks, both per founder:
1. The plan's allowance for the period, counted in Alpha (durable: it is what the founder paid
   for). Free: 3 board sessions a week (Monday to Sunday India time) and 3 quick tasks a day.
   Starter and Growth: everything once per purchase, counted from the moment it was paid.
   Pro: a new allowance every month, counted from the moment it was paid.
   Or, when the founder chooses it: one token they bought (billing), instead of the allowance.
2. Fair use per day, counted in Redis (short-lived): stops scripts and resold accounts.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone

from app.core.db import Databases
from app.core.ports import Counters, CountersUnavailableError, Database
from app.core.security import ApiError
from app.features.billing import service as billing
from app.features.billing.service import ActivePlan
from app.features.plans.service import Billing, Plan, Refill, TokenType
from app.features.quotas import repository
from app.features.quotas.models import AllowanceOut, FairUseOut, Kind, Reservation, UsageOut
from app.features.quotas.repository import PeriodStart
from app.features.users.service import CurrentUser

__all__ = ["AllowanceOut", "Kind", "Reservation", "UsageOut", "allowance", "give_back", "refund",
           "reserve", "usage"]

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
_FAIR_USE_KEEP_S = 2 * 24 * 3600  # a day's counter is kept 2 days, then Redis drops it


def _limit(plan: Plan, kind: Kind) -> int | None:
    """The plan's allowance for one kind. None means no fixed limit (fair use only)."""
    if kind is Kind.BOARD_SESSION:
        return plan.board_sessions
    if kind is Kind.DEEP_RESEARCH:
        return plan.deep_research
    if kind is Kind.CALL:
        return plan.calls
    return plan.quick_tasks


def _fair_use_limit(kind: Kind, fair_sessions: int, fair_tasks: int) -> int | None:
    if kind is Kind.BOARD_SESSION:
        return fair_sessions
    if kind is Kind.QUICK_TASK:
        return fair_tasks
    return None  # deep research and calls are already limited by the plan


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


# When a period started, and when the next one starts (None: it never refills).
Period = tuple[PeriodStart, datetime | None]


def _period(active: ActivePlan, kind: Kind, now: datetime) -> Period:
    """The current allowance period for `kind`."""
    plan = active.plan
    refill = _refill(plan, kind)
    if refill is Refill.DAILY:
        return now.astimezone(IST).date(), _midnight_ist(now)
    if refill is Refill.WEEKLY:
        return week_start(now), next_refill(now)
    if active.started_at is None:
        raise RuntimeError(f"Allowance periods for the {plan.name} plan need billing data.")
    if refill is Refill.NEVER:
        return _exact(active.started_at), None
    if plan.billing is Billing.MONTHLY_AUTOPAY:
        # Every paid month is its own purchase, so a month that is not paid gets no refill.
        return _exact(active.started_at), active.ends_at
    # Pro yearly, paid once: a new month starts on the same day of each month.
    months = 0
    while billing.add_months(active.started_at, months + 1) <= now:
        months += 1
    start = billing.add_months(active.started_at, months)
    return _exact(start), billing.add_months(active.started_at, months + 1)


def _exact(moment: datetime) -> datetime:
    """The exact moment (UTC, whole seconds), not the day: a second plan bought on the same day
    must start with its own full allowance."""
    return moment.astimezone(UTC).replace(tzinfo=None, microsecond=0)


def _seconds_until(moment: datetime, now: datetime) -> str:
    return str(max(1, int((moment - now).total_seconds())))


def _midnight_ist(now: datetime) -> datetime:
    return datetime.combine(now.astimezone(IST).date() + timedelta(days=1), time(0, 0), tzinfo=IST)


async def reserve(
    databases: Databases,
    counters: Counters,
    user: CurrentUser,
    active: ActivePlan,
    kind: Kind,
    fair_sessions: int,
    fair_tasks: int,
    token: TokenType | None = None,
    now: datetime | None = None,
) -> Reservation:
    """Take one unit of `kind` for this founder, or refuse with 403 or 429. With `token`, take
    one of their tokens of that type instead of the plan's allowance."""
    now = now or datetime.now(UTC)
    limit = _limit(active.plan, kind)
    if limit == 0 and token is None:
        raise ApiError(403, "not_in_plan", "Your plan does not include this.")

    alpha = databases.get("alpha")
    period: PeriodStart | None = None
    token_order_id: str | None = None
    if token is not None:
        token_order_id = await billing.take_token(alpha, user.user_id, token, now)
        if token_order_id is None:
            raise ApiError(403, "no_token", "You have no token of this type left.")
    elif limit is not None:
        period, refills_at = _period(active, kind, now)
        if not await repository.use_one(alpha, user.user_id, kind.value, period, limit):
            if refills_at is None:  # a one-time plan: waiting won't help
                raise ApiError(403, "plan_used_up", "You have used all of this on your plan.")
            retry = {"Retry-After": _seconds_until(refills_at, now)}
            raise ApiError(429, "allowance_used", "You have used all of this for now.", retry)
    taken = Reservation(
        user_id=user.user_id, kind=kind, period_start=period, token_order_id=token_order_id
    )

    fair_limit = _fair_use_limit(kind, fair_sessions, fair_tasks)
    fair_key = None
    if fair_limit is not None:
        today = now.astimezone(IST).date().isoformat()
        fair_key = f"fair:{kind.value}:{user.user_id}:{today}"
        try:
            count = await counters.add_one(fair_key, _FAIR_USE_KEEP_S)
        except CountersUnavailableError:
            await _give_back(alpha, taken)  # nothing may stay taken
            raise
        if count > fair_limit:
            await counters.take_one_back(fair_key)
            await _give_back(alpha, taken)
            retry = {"Retry-After": _seconds_until(_midnight_ist(now), now)}
            raise ApiError(429, "fair_use", "Daily fair-use limit reached. Try tomorrow.", retry)

    return taken.model_copy(update={"fair_use_key": fair_key})


async def refund(databases: Databases, counters: Counters, reservation: Reservation) -> None:
    """Give a unit back when the request failed on our side (a model error, a broken answer)."""
    alpha = databases.get("alpha")
    await _give_back(alpha, reservation)
    if reservation.fair_use_key is not None:
        await counters.take_one_back(reservation.fair_use_key)


async def give_back(databases: Databases, reservation: Reservation) -> None:
    """Give back a plan unit that has no fair-use counter (an included call), without Redis. Used
    when Disha cancels a call request from the admin API, which has no Redis connection."""
    if reservation.fair_use_key is not None:
        raise ValueError("This unit has a fair-use counter: use refund().")
    await _give_back(databases.get("alpha"), reservation)


def _start(period: Period | None) -> PeriodStart | None:
    return None if period is None else period[0]


async def _give_back(alpha: Database, taken: Reservation) -> None:
    if taken.token_order_id is not None:
        await billing.give_token_back(alpha, taken.user_id, taken.token_order_id)
    elif taken.period_start is not None:
        await repository.give_back(alpha, taken.user_id, taken.kind.value, taken.period_start)


async def allowance(
    databases: Databases,
    user: CurrentUser,
    active: ActivePlan,
    kind: Kind,
    now: datetime | None = None,
) -> AllowanceOut:
    """What the founder has used and has left of one kind this period (one query)."""
    now = now or datetime.now(UTC)
    limit = _limit(active.plan, kind)
    if not limit:  # None: no fixed limit; 0: not in the plan. Nothing is counted either way.
        left = None if limit is None else 0
        return AllowanceOut(kind=kind, limit=limit, used=0, left=left, refills_at=None)
    start, refills_at = _period(active, kind, now)
    used = await repository.used_in_period(databases.get("alpha"), user.user_id, kind.value, start)
    return AllowanceOut(
        kind=kind, limit=limit, used=used, left=max(0, limit - used), refills_at=refills_at
    )


async def usage(
    databases: Databases,
    counters: Counters,
    user: CurrentUser,
    active: ActivePlan,
    fair_sessions: int,
    fair_tasks: int,
    now: datetime | None = None,
) -> UsageOut:
    """What the founder has used and has left this period, and their fair use today."""
    now = now or datetime.now(UTC)
    plan = active.plan
    # Each kind's current period (None when the plan has no fixed limit for it).
    periods: dict[Kind, Period | None] = {}
    for kind in Kind:
        periods[kind] = None if _limit(plan, kind) is None else _period(active, kind, now)

    rows = await repository.used_in_periods(
        databases.get("alpha"),
        user.user_id,
        board_session_start=_start(periods[Kind.BOARD_SESSION]),
        deep_research_start=_start(periods[Kind.DEEP_RESEARCH]),
        quick_task_start=_start(periods[Kind.QUICK_TASK]),
        call_start=_start(periods[Kind.CALL]),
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
    return UsageOut(
        plan=plan.id, plan_ends_at=active.ends_at, allowances=allowances, fair_use=fair_use
    )
