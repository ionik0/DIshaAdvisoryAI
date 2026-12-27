"""Quotas: the only entry point other features may call.

The boardroom calls reserve() before running a board session (or deep research) and refund() if
it then fails on our side. Two checks, both per founder:
1. The plan's allowance for the period, counted in Alpha (durable: it is what the founder paid
   for). Free: 3 board sessions a week (Monday to Sunday India time).
   Starter and Growth: everything once per purchase, counted from the moment it was paid.
   Pro: a new allowance every month, counted from the moment it was paid. Up to 10 (monthly) or
   15 (yearly) unused sessions of last month are added to this month; carried sessions are used
   first and last one month only (docs/ANSWERS.md, row 144). When the month's sessions are used,
   Pro goes on with standard models instead of stopping (row 143): reserve() then takes nothing
   from the allowance and marks the reservation `standard`.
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
from app.features.plans.service import Billing, Plan, Refill, TokenType, WhenUsedUp
from app.features.quotas import repository
from app.features.quotas.models import AllowanceOut, FairUseOut, Kind, Reservation, UsageOut
from app.features.quotas.repository import PeriodStart, Used
from app.features.users.service import CurrentUser

__all__ = ["AllowanceOut", "Kind", "Reservation", "UsageOut", "allowance", "carry_from",
           "give_back", "refund", "reserve", "usage"]

IST = timezone(timedelta(hours=5, minutes=30))  # India has no daylight saving
_FAIR_USE_KEEP_S = 2 * 24 * 3600  # a day's counter is kept 2 days, then Redis drops it


def _limit(plan: Plan, kind: Kind) -> int:
    """The plan's allowance for one kind, before any carry-over."""
    if kind is Kind.BOARD_SESSION:
        return plan.board_sessions
    if kind is Kind.DEEP_RESEARCH:
        return plan.deep_research
    return plan.calls


def _fair_use_limit(kind: Kind, fair_sessions: int) -> int | None:
    if kind is Kind.BOARD_SESSION:
        return fair_sessions
    return None  # deep research and calls are already limited by the plan


def _goes_on_standard(plan: Plan, kind: Kind) -> bool:
    """True when this plan's board sessions go on with standard models once used (Pro)."""
    return kind is Kind.BOARD_SESSION and plan.when_used_up is WhenUsedUp.UNLIMITED_STANDARD


def week_start(now: datetime) -> date:
    """Monday of this week, India time."""
    today = now.astimezone(IST).date()
    return today - timedelta(days=today.weekday())


def next_refill(now: datetime) -> datetime:
    """Next Monday 00:00 India time."""
    return datetime.combine(week_start(now) + timedelta(days=7), time(0, 0), tzinfo=IST)


# When a period started, and when the next one starts (None: it never refills).
Period = tuple[PeriodStart, datetime | None]


def _months_since(started_at: datetime, now: datetime) -> int:
    """Whole months between a yearly plan's start and now (0 in its first month)."""
    months = 0
    while billing.add_months(started_at, months + 1) <= now:
        months += 1
    return months


def _period(active: ActivePlan, now: datetime) -> Period:
    """The current allowance period of the founder's plan."""
    plan = active.plan
    refill = plan.refill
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
    months = _months_since(active.started_at, now)
    start = billing.add_months(active.started_at, months)
    return _exact(start), billing.add_months(active.started_at, months + 1)


async def _previous_start(
    databases: Databases, user: CurrentUser, active: ActivePlan, now: datetime
) -> PeriodStart | None:
    """When the period before the current one started, if its unused sessions may carry over.
    None: nothing carries over (the plan has no carry-over, or this is its first month)."""
    plan = active.plan
    if plan.carry_over_sessions == 0 or active.started_at is None:
        return None
    if plan.billing is Billing.MONTHLY_AUTOPAY:
        # The month before must have been paid without a gap (autopay renewed it).
        before = await billing.previous_month_start(databases, user.user_id, active)
        return None if before is None else _exact(before)
    if plan.billing is Billing.YEARLY:
        months = _months_since(active.started_at, now)
        if months == 0:
            return None  # the first month of this purchase
        return _exact(billing.add_months(active.started_at, months - 1))
    return None


def carry_from(previous: Used | None, base: int, cap: int) -> int:
    """Sessions that carry into a new period from the period before it.

    Carried sessions are used first, so only the previous period's own unused sessions carry
    over (sessions it carried in itself are not passed on again: one month only, no stacking),
    and never more than `cap`. A previous period with no row used nothing.
    """
    used = previous.used if previous is not None else 0
    carried = previous.carried_in if previous is not None else 0
    used_of_own = max(0, used - carried)
    return min(cap, max(0, base - used_of_own))


async def _load(
    databases: Databases,
    user: CurrentUser,
    active: ActivePlan,
    kind: Kind,
    start: PeriodStart,
    now: datetime,
    used_needed: bool = True,
) -> Used:
    """This period's use and the sessions carried into it. Before the period's first use, the
    carried number is worked out from the period before (it is stored at the first use). With
    `used_needed=False` (reserve, which only needs the carried number) a period with nothing to
    carry is not read at all."""
    alpha = databases.get("alpha")
    previous_start = None
    if kind is Kind.BOARD_SESSION:
        previous_start = await _previous_start(databases, user, active, now)
    if previous_start is None:
        if not used_needed:
            return Used()
        return await repository.used_in_period(alpha, user.user_id, kind.value, start)
    current, previous = await repository.this_and_previous(
        alpha, user.user_id, kind.value, start, previous_start
    )
    if current is not None:
        return current  # its carried number was fixed when the period began
    plan = active.plan
    return Used(used=0, carried_in=carry_from(previous, plan.board_sessions,
                                               plan.carry_over_sessions))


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
    token: TokenType | None = None,
    now: datetime | None = None,
) -> Reservation:
    """Take one unit of `kind` for this founder, or refuse with 403 or 429. With `token`, take
    one of their tokens of that type instead of the plan's allowance. On Pro, once the month's
    sessions are used, returns a `standard` reservation that takes nothing from the allowance."""
    now = now or datetime.now(UTC)
    plan = active.plan
    limit = _limit(plan, kind)
    if limit == 0 and token is None:
        raise ApiError(403, "not_in_plan", "Your plan does not include this.")

    alpha = databases.get("alpha")
    period: PeriodStart | None = None
    token_order_id: str | None = None
    standard = False
    if token is not None:
        token_order_id = await billing.take_token(alpha, user.user_id, token, now)
        if token_order_id is None:
            raise ApiError(403, "no_token", "You have no token of this type left.")
    else:
        period, refills_at = _period(active, now)
        carried_in = 0
        if kind is Kind.BOARD_SESSION and plan.carry_over_sessions > 0:
            # Only plans with carry-over need the extra read; for the rest it is always 0.
            loaded = await _load(databases, user, active, kind, period, now, used_needed=False)
            carried_in = loaded.carried_in
        taken_one = await repository.use_one(
            alpha, user.user_id, kind.value, period, limit, carried_in
        )
        if not taken_one:
            if _goes_on_standard(plan, kind):
                period = None  # nothing was taken, so nothing is given back
                standard = True
            elif refills_at is None:  # a one-time plan: waiting won't help
                raise ApiError(403, "plan_used_up", "You have used all of this on your plan.")
            else:
                retry = {"Retry-After": _seconds_until(refills_at, now)}
                raise ApiError(429, "allowance_used", "You have used all of this for now.", retry)
    taken = Reservation(
        user_id=user.user_id, kind=kind, period_start=period, token_order_id=token_order_id,
        standard=standard,
    )

    fair_limit = _fair_use_limit(kind, fair_sessions)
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


async def _give_back(alpha: Database, taken: Reservation) -> None:
    if taken.token_order_id is not None:
        await billing.give_token_back(alpha, taken.user_id, taken.token_order_id)
    elif taken.period_start is not None:
        await repository.give_back(alpha, taken.user_id, taken.kind.value, taken.period_start)


def _allowance_out(
    plan: Plan, kind: Kind, used: Used, refills_at: datetime | None
) -> AllowanceOut:
    total = _limit(plan, kind) + used.carried_in
    return AllowanceOut(
        kind=kind,
        limit=total,
        used=used.used,
        left=max(0, total - used.used),
        refills_at=refills_at,
        carried_over=used.carried_in,
        standard_after=_goes_on_standard(plan, kind),
    )


async def allowance(
    databases: Databases,
    user: CurrentUser,
    active: ActivePlan,
    kind: Kind,
    now: datetime | None = None,
) -> AllowanceOut:
    """What the founder has used and has left of one kind this period."""
    now = now or datetime.now(UTC)
    if _limit(active.plan, kind) == 0:  # not in the plan: nothing is counted
        return AllowanceOut(kind=kind, limit=0, used=0, left=0, refills_at=None)
    start, refills_at = _period(active, now)
    used = await _load(databases, user, active, kind, start, now)
    return _allowance_out(active.plan, kind, used, refills_at)


async def usage(
    databases: Databases,
    counters: Counters,
    user: CurrentUser,
    active: ActivePlan,
    fair_sessions: int,
    now: datetime | None = None,
) -> UsageOut:
    """What the founder has used and has left this period, and their fair use today."""
    now = now or datetime.now(UTC)
    plan = active.plan
    start, refills_at = _period(active, now)
    rows = await repository.used_in_periods(
        databases.get("alpha"),
        user.user_id,
        board_session_start=start,
        deep_research_start=start,
        call_start=start,
    )
    used_by_kind = {
        row["kind"]: Used(used=int(row["used"]), carried_in=int(row["carried_in"])) for row in rows
    }
    # Board sessions that may have carried over need the period before too (Pro only).
    if plan.carry_over_sessions > 0:
        used_by_kind[Kind.BOARD_SESSION.value] = await _load(
            databases, user, active, Kind.BOARD_SESSION, start, now
        )

    allowances = []
    for kind in Kind:
        if _limit(plan, kind) == 0:
            allowances.append(AllowanceOut(kind=kind, limit=0, used=0, left=0, refills_at=None))
            continue
        used = used_by_kind.get(kind.value, Used())
        allowances.append(_allowance_out(plan, kind, used, refills_at))

    today = now.astimezone(IST).date().isoformat()
    fair_use = []
    for kind in Kind:
        fair_limit = _fair_use_limit(kind, fair_sessions)
        if fair_limit is not None:
            used_today = await counters.get(f"fair:{kind.value}:{user.user_id}:{today}")
            fair_use.append(FairUseOut(kind=kind, limit_per_day=fair_limit, used_today=used_today))
    return UsageOut(
        plan=plan.id, plan_ends_at=active.ends_at, allowances=allowances, fair_use=fair_use
    )
