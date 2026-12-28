"""Alpha DB access for billing.

plan_orders has one row per payment: a plan (tokens = 0), one month of an autopay plan
(subscription_id set), or tokens. A paid plan row is also the founder's plan until plan_ends_at.
subscriptions has one row per autopay permission. payment_plans remembers the monthly prices we
told the provider about.

Times are stored as plain UTC (TIMESTAMP without a time zone) and converted here, so nothing
depends on the database's own time zone. Founders' queries are keyed by their own user_id
(CLAUDE.md rule 9); only a payment confirmation looks a row up by its ID alone.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import LiteralString

from app.core.dates import utc_whole_seconds
from app.core.db import DuplicateRowError
from app.core.ports import Database, Row


def _from_db(moment: datetime | None) -> datetime | None:
    return None if moment is None else moment.replace(tzinfo=UTC)


def _read(row: Row | None) -> Row | None:
    if row is None:
        return None
    paid_at, ends_at = _from_db(row["paid_at"]), _from_db(row["plan_ends_at"])
    return {**row, "paid_at": paid_at, "plan_ends_at": ends_at}


# --- orders: one payment each -----------------------------------------------------------------

_ADD: LiteralString = (
    "INSERT INTO plan_orders (order_id, user_id, plan, tokens, amount_paise, college_code, "
    "status, created_at) VALUES (:order_id, :user_id, :plan, :tokens, :amount_paise, "
    ":college_code, 'created', :created_at)"
)

_SET_LINK: LiteralString = (
    "UPDATE plan_orders SET link_id = :link_id, link_url = :link_url, "
    "link_expires_at = :link_expires_at WHERE order_id = :order_id AND user_id = :user_id"
)

_FIND_OPEN: LiteralString = (
    "SELECT order_id, user_id, plan, tokens, amount_paise, status, link_id, link_url, paid_at, "
    "plan_ends_at FROM plan_orders WHERE user_id = :user_id AND status = 'created' "
    "AND plan = :plan AND tokens = :tokens AND amount_paise = :amount_paise "
    "AND link_expires_at > :open_after ORDER BY created_at DESC FETCH FIRST 1 ROWS ONLY"
)

_GET_MINE: LiteralString = (
    "SELECT order_id, user_id, plan, tokens, amount_paise, status, link_id, link_url, paid_at, "
    "plan_ends_at FROM plan_orders WHERE order_id = :order_id AND user_id = :user_id"
)

_GET: LiteralString = (
    "SELECT order_id, user_id, plan, tokens, amount_paise, status, link_id, link_url, paid_at, "
    "plan_ends_at FROM plan_orders WHERE order_id = :order_id"
)

# Only an unpaid order changes, so the same payment reported twice (or by the webhook and the
# page at the same moment) counts once.
_MARK_PAID: LiteralString = (
    "UPDATE plan_orders SET status = 'paid', payment_id = :payment_id, paid_at = :paid_at, "
    "plan_ends_at = :plan_ends_at WHERE order_id = :order_id AND status = 'created'"
)

# The latest purchase wins: a new plan replaces the one before it. A month of a plan still on
# autopay counts a little longer, while the provider charges the next one.
_ACTIVE: LiteralString = (
    "SELECT o.plan, o.paid_at, o.plan_ends_at FROM plan_orders o WHERE o.user_id = :user_id "
    "AND o.status = 'paid' AND o.tokens = 0 AND (o.plan_ends_at > :now "
    "OR (o.plan_ends_at > :grace_after AND EXISTS (SELECT 1 FROM subscriptions s "
    "WHERE s.subscription_id = o.subscription_id AND s.status = 'active'))) "
    "ORDER BY o.paid_at DESC FETCH FIRST 1 ROWS ONLY"
)


async def add(
    alpha: Database,
    order_id: str,
    user_id: str,
    plan: str,
    tokens: int,
    amount_paise: int,
    college_code: str | None,
    now: datetime,
) -> None:
    params = {
        "order_id": order_id, "user_id": user_id, "plan": plan, "tokens": tokens,
        "amount_paise": amount_paise, "college_code": college_code,
        "created_at": utc_whole_seconds(now),
    }
    await alpha.execute(_ADD, params)


async def set_link(
    alpha: Database, order_id: str, user_id: str, link_id: str, link_url: str, expires_at: datetime
) -> None:
    params = {
        "order_id": order_id, "user_id": user_id, "link_id": link_id, "link_url": link_url,
        "link_expires_at": utc_whole_seconds(expires_at),
    }
    await alpha.execute(_SET_LINK, params)


async def find_open(
    alpha: Database, user_id: str, plan: str, tokens: int, amount_paise: int, open_after: datetime
) -> Row | None:
    """An unpaid order for the same thing at the same price whose payment page still works."""
    params = {
        "user_id": user_id, "plan": plan, "tokens": tokens, "amount_paise": amount_paise,
        "open_after": utc_whole_seconds(open_after),
    }
    return _read(await alpha.fetch_one(_FIND_OPEN, params))


async def get_mine(alpha: Database, user_id: str, order_id: str) -> Row | None:
    params = {"order_id": order_id, "user_id": user_id}
    return _read(await alpha.fetch_one(_GET_MINE, params))


async def get(alpha: Database, order_id: str) -> Row | None:
    """Any founder's order. Only for confirming a payment, never for a founder's request."""
    return _read(await alpha.fetch_one(_GET, {"order_id": order_id}))


async def mark_paid(
    alpha: Database, order_id: str, payment_id: str, paid_at: datetime, plan_ends_at: datetime
) -> bool:
    """True if this call counted the payment; False if it was already counted."""
    params = {
        "order_id": order_id, "payment_id": payment_id, "paid_at": utc_whole_seconds(paid_at),
        "plan_ends_at": utc_whole_seconds(plan_ends_at),
    }
    return await alpha.execute(_MARK_PAID, params) == 1


async def active(
    alpha: Database, user_id: str, now: datetime, grace_after: datetime
) -> Row | None:
    params = {"user_id": user_id, "now": utc_whole_seconds(now),
              "grace_after": utc_whole_seconds(grace_after)}
    return _read(await alpha.fetch_one(_ACTIVE, params))


# The paid month of the same plan just before the one that started at :started_at, if it was
# still running (or within the autopay grace) when that one started: a month paid without a gap.
# Uses ix_plan_orders_user (user_id, status, plan_ends_at).
_MONTH_BEFORE: LiteralString = (
    "SELECT paid_at, plan_ends_at FROM plan_orders WHERE user_id = :user_id AND status = 'paid' "
    "AND tokens = 0 AND plan = :plan AND paid_at < :started_at AND plan_ends_at >= :ended_after "
    "ORDER BY paid_at DESC FETCH FIRST 1 ROWS ONLY"
)


async def month_before(
    alpha: Database, user_id: str, plan: str, started_at: datetime, ended_after: datetime
) -> Row | None:
    params = {
        "user_id": user_id,
        "plan": plan,
        "started_at": utc_whole_seconds(started_at),
        "ended_after": utc_whole_seconds(ended_after),
    }
    return _read(await alpha.fetch_one(_MONTH_BEFORE, params))


# --- the admin dashboard ----------------------------------------------------------------------
# Read-only. The admin API checks the admin list before any of these run.

# The plan each of up to 20 founders is on: the same rule as _ACTIVE (keep the two conditions the
# same), with each founder's latest purchase picked by ROW_NUMBER, all in one query. The 20 bind
# names are written out so the SQL never changes; an unused one is NULL and matches nothing.
MAX_IDS = 20
_ACTIVE_FOR_IDS: LiteralString = (
    "SELECT user_id, plan, paid_at, plan_ends_at FROM ("
    "SELECT o.user_id, o.plan, o.paid_at, o.plan_ends_at, "
    "ROW_NUMBER() OVER (PARTITION BY o.user_id ORDER BY o.paid_at DESC) AS rn "
    "FROM plan_orders o WHERE o.user_id IN ("
    ":u0, :u1, :u2, :u3, :u4, :u5, :u6, :u7, :u8, :u9, "
    ":u10, :u11, :u12, :u13, :u14, :u15, :u16, :u17, :u18, :u19) "
    "AND o.status = 'paid' AND o.tokens = 0 AND (o.plan_ends_at > :now "
    "OR (o.plan_ends_at > :grace_after AND EXISTS (SELECT 1 FROM subscriptions s "
    "WHERE s.subscription_id = o.subscription_id AND s.status = 'active')))"
    ") WHERE rn = 1 FETCH FIRST :limit ROWS ONLY"
)

# How many founders are on each paid plan right now (same rule as _ACTIVE).
_PLANS_NOW: LiteralString = (
    "SELECT plan, COUNT(*) AS founders FROM ("
    "SELECT o.plan, ROW_NUMBER() OVER (PARTITION BY o.user_id ORDER BY o.paid_at DESC) AS rn "
    "FROM plan_orders o WHERE o.user_id IS NOT NULL "
    "AND o.status = 'paid' AND o.tokens = 0 AND (o.plan_ends_at > :now "
    "OR (o.plan_ends_at > :grace_after AND EXISTS (SELECT 1 FROM subscriptions s "
    "WHERE s.subscription_id = o.subscription_id AND s.status = 'active')))"
    ") WHERE rn = 1 GROUP BY plan FETCH FIRST :limit ROWS ONLY"
)

# Every paid purchase ever, by plan or token board: how many founders bought it and how often.
# A deleted founder's purchases have no user_id any more; they still count as purchases.
_SALES: LiteralString = (
    "SELECT plan, CASE WHEN tokens = 0 THEN 'plan' ELSE 'tokens' END AS kind, "
    "COUNT(DISTINCT user_id) AS founders, COUNT(*) AS purchases, SUM(tokens) AS tokens "
    "FROM plan_orders WHERE status = 'paid' "
    "GROUP BY plan, CASE WHEN tokens = 0 THEN 'plan' ELSE 'tokens' END "
    "FETCH FIRST :limit ROWS ONLY"
)

_ORDERS_OF: LiteralString = (
    "SELECT order_id, plan, tokens, amount_paise, status, subscription_id, created_at, paid_at, "
    "plan_ends_at FROM plan_orders WHERE user_id = :user_id "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)


def id_params(user_ids: list[str]) -> dict[str, object]:
    """Binds :u0 to :u19 for an IN list of up to 20 user IDs (unused ones are NULL)."""
    if len(user_ids) > MAX_IDS:
        raise ValueError("At most 20 user IDs at once.")
    params: dict[str, object] = {f"u{i}": None for i in range(MAX_IDS)}
    for i, user_id in enumerate(user_ids):
        params[f"u{i}"] = user_id
    return params


async def active_for_ids(
    alpha: Database, user_ids: list[str], now: datetime, grace_after: datetime
) -> list[Row]:
    if not user_ids:
        return []
    params = {**id_params(user_ids), "now": utc_whole_seconds(now),
              "grace_after": utc_whole_seconds(grace_after)}
    rows = await alpha.fetch_all(_ACTIVE_FOR_IDS, params, limit=MAX_IDS)
    return [row for row in (_read(row) for row in rows) if row is not None]


async def plans_now(alpha: Database, now: datetime, grace_after: datetime) -> list[Row]:
    params = {"now": utc_whole_seconds(now), "grace_after": utc_whole_seconds(grace_after)}
    return await alpha.fetch_all(_PLANS_NOW, params, limit=20)


async def sales(alpha: Database) -> list[Row]:
    return await alpha.fetch_all(_SALES, {}, limit=40)

_SUBSCRIPTIONS_OF: LiteralString = (
    "SELECT subscription_id, plan, amount_paise, status, created_at FROM subscriptions "
    "WHERE user_id = :user_id ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)


async def subscriptions_of(alpha: Database, user_id: str, limit: int) -> list[Row]:
    """A founder's autopay setups, newest first (admin founder page)."""
    rows = await alpha.fetch_all(_SUBSCRIPTIONS_OF, {"user_id": user_id}, limit=limit)
    return [{**row, "created_at": _from_db(row["created_at"])} for row in rows]


async def orders_of(alpha: Database, user_id: str, limit: int) -> list[Row]:
    rows = await alpha.fetch_all(_ORDERS_OF, {"user_id": user_id}, limit=limit)
    return [
        {**row, "created_at": _from_db(row["created_at"]), "paid_at": _from_db(row["paid_at"]),
         "plan_ends_at": _from_db(row["plan_ends_at"])}
        for row in rows
    ]


# --- tokens -----------------------------------------------------------------------------------

_TOKENS_LEFT: LiteralString = (
    "SELECT plan, SUM(tokens - tokens_used) AS tokens_left, MIN(plan_ends_at) AS first_ends_at "
    "FROM plan_orders WHERE user_id = :user_id AND status = 'paid' AND tokens_used < tokens "
    "AND plan_ends_at > :now GROUP BY plan FETCH FIRST :limit ROWS ONLY"
)

_NEXT_ONE: LiteralString = (
    "SELECT order_id FROM plan_orders WHERE user_id = :user_id AND status = 'paid' "
    "AND plan = :plan AND tokens_used < tokens AND plan_ends_at > :now "
    "ORDER BY plan_ends_at FETCH FIRST 1 ROWS ONLY"
)

# Checks again that one is left, so two requests at once can't both take the last one.
_USE_ONE: LiteralString = (
    "UPDATE plan_orders SET tokens_used = tokens_used + 1 "
    "WHERE order_id = :order_id AND user_id = :user_id AND tokens_used < tokens"
)

_GIVE_BACK: LiteralString = (
    "UPDATE plan_orders SET tokens_used = tokens_used - 1 "
    "WHERE order_id = :order_id AND user_id = :user_id AND tokens_used > 0"
)


async def tokens_left(alpha: Database, user_id: str, now: datetime) -> list[Row]:
    """One row per board type the founder has unused tokens for."""
    params = {"user_id": user_id, "now": utc_whole_seconds(now)}
    rows = await alpha.fetch_all(_TOKENS_LEFT, params, limit=10)
    return [{**row, "first_ends_at": _from_db(row["first_ends_at"])} for row in rows]


async def next_token(alpha: Database, user_id: str, plan: str, now: datetime) -> str | None:
    """The purchase to take a token from: the one that expires first."""
    params = {"user_id": user_id, "plan": plan, "now": utc_whole_seconds(now)}
    row = await alpha.fetch_one(_NEXT_ONE, params)
    return None if row is None else str(row["order_id"])


async def use_token(alpha: Database, user_id: str, order_id: str) -> bool:
    return await alpha.execute(_USE_ONE, {"order_id": order_id, "user_id": user_id}) == 1


async def give_token_back(alpha: Database, user_id: str, order_id: str) -> None:
    await alpha.execute(_GIVE_BACK, {"order_id": order_id, "user_id": user_id})


# --- autopay ----------------------------------------------------------------------------------

_ADD_SUBSCRIPTION: LiteralString = (
    "INSERT INTO subscriptions (subscription_id, user_id, plan, amount_paise, college_code, "
    "status, created_at) VALUES (:subscription_id, :user_id, :plan, :amount_paise, "
    ":college_code, 'created', :created_at)"
)

_SET_SUBSCRIPTION_LINK: LiteralString = (
    "UPDATE subscriptions SET provider_id = :provider_id, link_url = :link_url, "
    "link_expires_at = :link_expires_at "
    "WHERE subscription_id = :subscription_id AND user_id = :user_id"
)

_FIND_OPEN_SUBSCRIPTION: LiteralString = (
    "SELECT subscription_id, link_url FROM subscriptions WHERE user_id = :user_id "
    "AND status = 'created' AND plan = :plan AND amount_paise = :amount_paise "
    "AND link_expires_at > :open_after ORDER BY created_at DESC FETCH FIRST 1 ROWS ONLY"
)

_GET_MY_SUBSCRIPTION: LiteralString = (
    "SELECT subscription_id, plan, status, provider_id, link_url FROM subscriptions "
    "WHERE subscription_id = :subscription_id AND user_id = :user_id"
)

_GET_BY_PROVIDER_ID: LiteralString = (
    "SELECT subscription_id, user_id, plan, amount_paise, college_code, status "
    "FROM subscriptions WHERE provider_id = :provider_id"
)

# Everything that can still charge this founder: running autopay, and pages still open to pay.
_CAN_CHARGE: LiteralString = (
    "SELECT subscription_id, provider_id, status FROM subscriptions WHERE user_id = :user_id "
    "AND provider_id IS NOT NULL AND (status = 'active' "
    "OR (status = 'created' AND link_expires_at > :now)) FETCH FIRST :limit ROWS ONLY"
)

_SET_STATUS: LiteralString = (
    "UPDATE subscriptions SET status = :status WHERE subscription_id = :subscription_id"
)

# payment_id is unique, so a month reported twice is saved once (DuplicateRowError).
_ADD_MONTH: LiteralString = (
    "INSERT INTO plan_orders (order_id, user_id, plan, tokens, amount_paise, college_code, "
    "status, payment_id, created_at, paid_at, plan_ends_at, subscription_id) "
    "VALUES (:order_id, :user_id, :plan, 0, :amount_paise, :college_code, 'paid', :payment_id, "
    ":paid_at, :paid_at, :plan_ends_at, :subscription_id)"
)

_GET_PROVIDER_PLAN: LiteralString = (
    "SELECT provider_plan_id FROM payment_plans WHERE plan = :plan AND amount_paise = :amount_paise"
)

_ADD_PROVIDER_PLAN: LiteralString = (
    "INSERT INTO payment_plans (plan, amount_paise, provider_plan_id, created_at) "
    "VALUES (:plan, :amount_paise, :provider_plan_id, :created_at)"
)


async def add_subscription(
    alpha: Database,
    subscription_id: str,
    user_id: str,
    plan: str,
    amount_paise: int,
    college_code: str | None,
    now: datetime,
) -> None:
    params = {
        "subscription_id": subscription_id, "user_id": user_id, "plan": plan,
        "amount_paise": amount_paise, "college_code": college_code,
        "created_at": utc_whole_seconds(now),
    }
    await alpha.execute(_ADD_SUBSCRIPTION, params)


async def set_subscription_link(
    alpha: Database,
    subscription_id: str,
    user_id: str,
    provider_id: str,
    link_url: str,
    expires_at: datetime,
) -> None:
    params = {
        "subscription_id": subscription_id, "user_id": user_id, "provider_id": provider_id,
        "link_url": link_url, "link_expires_at": utc_whole_seconds(expires_at),
    }
    await alpha.execute(_SET_SUBSCRIPTION_LINK, params)


async def find_open_subscription(
    alpha: Database, user_id: str, plan: str, amount_paise: int, open_after: datetime
) -> Row | None:
    params = {
        "user_id": user_id, "plan": plan, "amount_paise": amount_paise,
        "open_after": utc_whole_seconds(open_after),
    }
    return await alpha.fetch_one(_FIND_OPEN_SUBSCRIPTION, params)


async def get_my_subscription(
    alpha: Database, user_id: str, subscription_id: str
) -> Row | None:
    params = {"subscription_id": subscription_id, "user_id": user_id}
    return await alpha.fetch_one(_GET_MY_SUBSCRIPTION, params)


async def get_by_provider_id(alpha: Database, provider_id: str) -> Row | None:
    """Any founder's subscription. Only for confirming a payment."""
    return await alpha.fetch_one(_GET_BY_PROVIDER_ID, {"provider_id": provider_id})


async def can_charge(alpha: Database, user_id: str, now: datetime) -> list[Row]:
    params = {"user_id": user_id, "now": utc_whole_seconds(now)}
    return await alpha.fetch_all(_CAN_CHARGE, params, limit=20)


async def set_status(alpha: Database, subscription_id: str, status: str) -> None:
    await alpha.execute(_SET_STATUS, {"subscription_id": subscription_id, "status": status})


async def add_month(
    alpha: Database,
    order_id: str,
    subscription: Row,
    payment_id: str,
    paid_at: datetime,
    plan_ends_at: datetime,
) -> bool:
    """Save one paid month. False if this payment was saved before."""
    params = {
        "order_id": order_id, "user_id": subscription["user_id"], "plan": subscription["plan"],
        "amount_paise": subscription["amount_paise"],
        "college_code": subscription["college_code"], "payment_id": payment_id,
        "paid_at": utc_whole_seconds(paid_at), "plan_ends_at": utc_whole_seconds(plan_ends_at),
        "subscription_id": subscription["subscription_id"],
    }
    try:
        await alpha.execute(_ADD_MONTH, params)
    except DuplicateRowError:
        return False
    return True


async def get_provider_plan(alpha: Database, plan: str, amount_paise: int) -> str | None:
    params = {"plan": plan, "amount_paise": amount_paise}
    row = await alpha.fetch_one(_GET_PROVIDER_PLAN, params)
    return None if row is None else str(row["provider_plan_id"])


async def add_provider_plan(
    alpha: Database, plan: str, amount_paise: int, provider_plan_id: str, now: datetime
) -> None:
    params = {
        "plan": plan, "amount_paise": amount_paise, "provider_plan_id": provider_plan_id,
        "created_at": utc_whole_seconds(now),
    }
    try:
        await alpha.execute(_ADD_PROVIDER_PLAN, params)
    except DuplicateRowError:
        return  # another request saved one a moment ago; both work
