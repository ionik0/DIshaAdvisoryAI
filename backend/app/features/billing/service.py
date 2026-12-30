"""Billing: buying plans and tokens, and the plan a founder is on. The only entry point for other
features (docs/ANSWERS.md, rows 82, 84 and 85).

What is sold:
- Starter, Growth and Pro yearly: one payment each. The plan ends after its months.
- Pro monthly: autopay. The founder allows it once; the provider then charges every month.
- Tokens: one payment for 1 or 5. Each runs one board session of its type.

How a payment works:
1. The server sets the price from the plan table, saves a row, and gets a payment page from the
   provider (Razorpay). The founder pays there.
2. The payment is confirmed in one of two ways, both ending in the same check:
   - the provider sends a signed message to our webhook (webhook()), or
   - the "thank you" page asks us, and we ask the provider directly (check_order()). This covers
     a lost webhook and local testing, where the provider can't reach this PC.
   What the browser says is never trusted.
3. _confirm() (one payment) or _confirm_month() (autopay) compares the payment with our row and
   counts it once. Every paid month is saved as its own order, so the rest of the app sees Pro
   monthly like any other paid plan.

active_plan() is the FastAPI dependency that tells an endpoint which plan the founder is on.
"""

from __future__ import annotations

import asyncio
import calendar
import logging
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings
from app.core.db import Databases, DuplicateRowError, get_databases
from app.core.ports import (
    BadSignatureError,
    Database,
    PaymentError,
    PaymentGateway,
    PaymentState,
    Row,
    SubscriptionState,
)
from app.core.security import ApiError
from app.features.agents import service as agents
from app.features.billing import repository
from app.features.billing.config import (
    AUTOPAY_GRACE,
    AUTOPAY_MONTHS,
    LINK_LIFETIME,
    LINK_REUSE_MIN_LEFT,
)
from app.features.billing.models import (
    ActivePlan,
    AutopayRecord,
    BuyInput,
    BuyTokensInput,
    CheckOutcome,
    CheckoutOut,
    FounderBilling,
    MyPlanOut,
    OrderOut,
    OrderStatus,
    PaymentCheck,
    PaymentRecord,
    PlanCount,
    TokensLeft,
)
from app.features.consent.service import require_consent
from app.features.plans import service as plans
from app.features.plans.service import Billing, ModelTier, Plan, PlanId, TokenType
from app.features.users.service import CurrentUser

__all__ = [
    "FREE",
    "ActivePlan",
    "CheckOutcome",
    "FounderBilling",
    "PaymentCheck",
    "PlanCount",
    "active_plan",
    "active_plans_for",
    "add_months",
    "admin_check_payment",
    "buy_plan",
    "buy_tokens",
    "cancel_autopay",
    "check_order",
    "founder_billing",
    "get_active",
    "get_gateway",
    "give_token_back",
    "my_plan",
    "plan_counts",
    "previous_month_start",
    "stop_autopay",
    "take_token",
    "webhook",
]

log = logging.getLogger(__name__)

FREE = ActivePlan(plan=plans.get_plan(PlanId.FREE))
_PAISE_PLACES = Decimal("0.01")  # rupees are shown with 2 places


# --- the plan a founder is on -----------------------------------------------------------------


def _active_from(row: Row) -> ActivePlan:
    """The plan a paid order row stands for (its plan, when it was paid and when it ends)."""
    return ActivePlan(
        plan=plans.get_plan(row["plan"]), started_at=row["paid_at"], ends_at=row["plan_ends_at"]
    )


def _autopay_on(charging: list[Row]) -> bool:
    """True when one of the founder's autopay subscriptions is running."""
    return any(row["status"] == "active" for row in charging)


def _tokens_left(token_rows: list[Row]) -> list[TokensLeft]:
    """The founder's unused tokens, one entry per board type."""
    tokens = []
    for row in token_rows:
        token = plans.token_for_board(row["plan"])
        tokens.append(TokensLeft(token=token.id, name=token.name, left=int(row["tokens_left"]),
                                 first_ends_at=row["first_ends_at"]))
    return tokens


async def get_active(databases: Databases, user_id: str, now: datetime | None = None) -> ActivePlan:
    """The latest plan the founder paid for that hasn't ended, else Free."""
    now = now or datetime.now(UTC)
    row = await repository.active(databases.get("alpha"), user_id, now, now - AUTOPAY_GRACE)
    return FREE if row is None else _active_from(row)


async def previous_month_start(
    databases: Databases, user_id: str, active: ActivePlan
) -> datetime | None:
    """When the founder's previous paid month of an autopay plan started, if that month ran up
    to this one without a gap (autopay renewed it). None otherwise: the first month, a month
    after a gap, or a plan that is not on autopay. Used for Pro monthly's carry-over (quotas)."""
    if active.plan.billing is not Billing.MONTHLY_AUTOPAY or active.started_at is None:
        return None
    row = await repository.month_before(
        databases.get("alpha"), user_id, active.plan.id.value, active.started_at,
        active.started_at - AUTOPAY_GRACE,
    )
    return None if row is None else row["paid_at"]


# --- the admin dashboard (read-only; the admin API checks the admin list first) -------------

MAX_PAYMENTS_SHOWN = 20
MAX_AUTOPAY_SHOWN = 10  # autopay setups on the admin founder page


async def active_plans_for(
    databases: Databases, user_ids: list[str], now: datetime | None = None
) -> dict[str, ActivePlan]:
    """The plan each of up to 20 founders is on, in one query. A founder missing from the
    result is on Free."""
    now = now or datetime.now(UTC)
    rows = await repository.active_for_ids(
        databases.get("alpha"), user_ids, now, now - AUTOPAY_GRACE
    )
    return {row["user_id"]: _active_from(row) for row in rows}


async def plan_counts(databases: Databases, now: datetime | None = None) -> list[PlanCount]:
    """Each paid plan and token board: founders on it now, founders who bought it, purchases.
    Most bought first."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    now_rows, sale_rows = await asyncio.gather(
        repository.plans_now(alpha, now, now - AUTOPAY_GRACE), repository.sales(alpha)
    )
    on_now = {row["plan"]: int(row["founders"]) for row in now_rows}
    counts = [
        PlanCount(
            plan=row["plan"],
            plan_name=plans.get_plan(row["plan"]).name,
            kind=row["kind"],
            on_it_now=on_now.get(row["plan"], 0) if row["kind"] == "plan" else 0,
            founders=int(row["founders"] or 0),
            purchases=int(row["purchases"] or 0),
            tokens=int(row["tokens"] or 0),
        )
        for row in sale_rows
    ]
    counts.sort(key=lambda count: count.purchases, reverse=True)
    return counts


async def founder_billing(
    databases: Databases, user_id: str, now: datetime | None = None
) -> FounderBilling:
    """One founder's plan, end date, autopay, tokens and last 20 payments (admin founder page)."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    active, charging, token_rows, order_rows, subscription_rows = await asyncio.gather(
        get_active(databases, user_id, now),
        repository.can_charge(alpha, user_id, now),
        repository.tokens_left(alpha, user_id, now),
        repository.orders_of(alpha, user_id, MAX_PAYMENTS_SHOWN),
        repository.subscriptions_of(alpha, user_id, MAX_AUTOPAY_SHOWN),
    )
    payments = [
        PaymentRecord(
            order_id=row["order_id"],
            plan=row["plan"],
            tokens=int(row["tokens"]),
            amount_inr=_rupees(row["amount_paise"]),
            status=OrderStatus.PAID if row["status"] == "paid" else OrderStatus.PENDING,
            autopay=row["subscription_id"] is not None,
            created_at=row["created_at"],
            paid_at=row["paid_at"],
            plan_ends_at=row["plan_ends_at"],
        )
        for row in order_rows
    ]
    setups = [
        AutopayRecord(
            subscription_id=row["subscription_id"],
            plan=row["plan"],
            amount_inr=_rupees(row["amount_paise"]),
            status=row["status"],
            created_at=row["created_at"],
        )
        for row in subscription_rows
    ]
    return FounderBilling(
        plan=active.plan.id,
        plan_name=active.plan.name,
        started_at=active.started_at,
        ends_at=active.ends_at,
        autopay=_autopay_on(charging),
        tokens=_tokens_left(token_rows),
        payments=payments,
        autopay_setups=setups,
    )


def _rupees(amount_paise: object) -> Decimal:
    """Paise from the database as rupees with 2 places, exactly (no float)."""
    return (Decimal(int(amount_paise)) / 100).quantize(_PAISE_PLACES)


async def active_plan(
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
) -> ActivePlan:
    """FastAPI dependency: the signed-in founder's plan, read once per request."""
    return await get_active(databases, user.user_id)


def get_gateway(request: Request) -> PaymentGateway:
    """FastAPI dependency: the payment provider opened at startup, or 503 when not set up."""
    gateway = request.app.state.payments
    if gateway is None:
        raise _unavailable()
    return gateway


def _unavailable() -> ApiError:
    return ApiError(
        503, "payments_unavailable", "Payments are not available right now. Please try again later."
    )


def _can_deliver(plan: Plan, settings: Settings) -> bool:
    """Never take real money for a board that can't run: its models must be approved, and for a
    plan on paid models, paid models must be switched on (a daily spend limit above 0) and
    Amazon Bedrock, which runs them, must be set up (BEDROCK_API_KEY). Development uses test
    payments, so it may sell anything."""
    if not settings.is_production:
        return True
    try:
        agents.model_for(plan)
    except RuntimeError:
        return False
    if plan.models is ModelTier.FREE:
        return True
    paid_models_on = settings.daily_spend_limit_usd > 0
    bedrock_set_up = bool(settings.bedrock_api_key.get_secret_value())
    return paid_models_on and bedrock_set_up


async def my_plan(
    databases: Databases,
    user: CurrentUser,
    active: ActivePlan,
    payments_on: bool,
    settings: Settings,
    now: datetime | None = None,
) -> MyPlanOut:
    """The founder's plan, their tokens, and what they can buy now."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    charging, token_rows = await asyncio.gather(
        repository.can_charge(alpha, user.user_id, now),
        repository.tokens_left(alpha, user.user_id, now),
    )
    on_sale: list[PlanId] = []
    tokens_on_sale: list[TokenType] = []
    if payments_on:
        for plan_id in PlanId:
            plan = plans.get_plan(plan_id)
            if plan.billing is not Billing.NONE and _can_deliver(plan, settings):
                on_sale.append(plan_id)
        for token_type in TokenType:
            board = plans.get_plan(plans.get_token(token_type).runs)
            if _can_deliver(board, settings):
                tokens_on_sale.append(token_type)
    return MyPlanOut(
        plan=active.plan.id,
        plan_name=active.plan.name,
        ends_at=active.ends_at,
        autopay=_autopay_on(charging),
        tokens=_tokens_left(token_rows),
        on_sale=on_sale,
        tokens_on_sale=tokens_on_sale,
    )


# --- dates ------------------------------------------------------------------------------------


def add_months(start: datetime, months: int) -> datetime:
    """The same day and time some months later. The 31st becomes the last day of a shorter
    month."""
    month_index = start.month - 1 + months
    year, month = start.year + month_index // 12, month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return start.replace(year=year, month=month, day=day)


def plan_end(plan: Plan, start: datetime) -> datetime:
    """When a plan paid once at `start` ends: its months, then its extra days."""
    if plan.expires_after_months is None:
        raise ValueError(f"The {plan.name} plan has no fixed length.")
    end = add_months(start, plan.expires_after_months)
    return end + timedelta(days=plan.expires_after_extra_days)


# --- buying -----------------------------------------------------------------------------------


async def buy_plan(
    databases: Databases,
    gateway: PaymentGateway,
    settings: Settings,
    user: CurrentUser,
    active: ActivePlan,
    data: BuyInput,
    now: datetime | None = None,
) -> CheckoutOut:
    """Start buying a plan. Returns the payment page to send the founder to."""
    now = now or datetime.now(UTC)
    plan = plans.get_plan(data.plan)
    if plan.billing is Billing.NONE:
        raise ApiError(409, "not_on_sale", "This plan is free.")
    _check_can_deliver(plan, settings)
    alpha = databases.get("alpha")
    # A new plan next to running autopay would mean paying for both.
    if _autopay_on(await repository.can_charge(alpha, user.user_id, now)):
        raise ApiError(409, "autopay_on", "Turn off autopay for your current plan first.")
    if active.ends_at is not None and not data.replace_current:
        raise ApiError(
            409,
            "plan_active",
            "You already have a paid plan. Buying a new one replaces it, and what is left on it "
            "is lost.",
        )
    if plan.billing is Billing.MONTHLY_AUTOPAY:
        return await _start_autopay(alpha, gateway, user, plan, data.college_code, now)
    return await _start_payment(
        alpha, gateway, settings, user, plan.id, 0, plan.price_inr * 100,
        f"Disha {plan.name} plan", data.college_code, now,
    )


async def buy_tokens(
    databases: Databases,
    gateway: PaymentGateway,
    settings: Settings,
    user: CurrentUser,
    data: BuyTokensInput,
    now: datetime | None = None,
) -> CheckoutOut:
    """Start buying 1 token or a bundle. Any founder may, on any plan."""
    now = now or datetime.now(UTC)
    token = plans.get_token(data.token)
    _check_can_deliver(plans.get_plan(token.runs), settings)
    if data.quantity == plans.TOKEN_BUNDLE_SIZE:
        amount_paise = int(token.bundle_price_inr * 100)  # a Decimal with 2 places: exact
    else:
        amount_paise = token.price_inr * 100
    return await _start_payment(
        databases.get("alpha"), gateway, settings, user, token.runs, data.quantity, amount_paise,
        f"Disha {token.name} token x {data.quantity}", None, now,
    )


def _check_can_deliver(plan: Plan, settings: Settings) -> None:
    if not _can_deliver(plan, settings):
        log.error("not sold: the models are not ready", extra={"plan": plan.id.value})
        raise _unavailable()


async def _start_payment(
    alpha: Database,
    gateway: PaymentGateway,
    settings: Settings,
    user: CurrentUser,
    plan_id: PlanId,
    tokens: int,
    amount_paise: int,
    description: str,
    college_code: str | None,
    now: datetime,
) -> CheckoutOut:
    """One payment: for a plan (tokens = 0), or for tokens that run this plan's board."""
    open_order = await repository.find_open(
        alpha, user.user_id, plan_id.value, tokens, amount_paise, now + LINK_REUSE_MIN_LEFT
    )
    if open_order is not None:
        return CheckoutOut(order_id=open_order["order_id"], payment_url=open_order["link_url"],
                           comes_back=True)

    # Our row first, so a payment can always be matched to an order.
    order_id = uuid.uuid4().hex
    await repository.add(
        alpha, order_id, user.user_id, plan_id.value, tokens, amount_paise, college_code, now
    )
    expires_at = now + LINK_LIFETIME
    try:
        link = await gateway.create_link(
            order_id=order_id,
            amount_paise=amount_paise,
            description=description,
            return_url=f"{settings.app_url.rstrip('/')}/plans/paid/{order_id}",
            expires_at=expires_at,
        )
    except PaymentError as exc:
        log.warning("payment page not created", extra={"reason": str(exc)})
        raise _unavailable() from exc
    await repository.set_link(alpha, order_id, user.user_id, link.link_id, link.url, expires_at)
    log.info("order created", extra={"plan": plan_id.value, "tokens": tokens})
    return CheckoutOut(order_id=order_id, payment_url=link.url, comes_back=True)


async def _start_autopay(
    alpha: Database,
    gateway: PaymentGateway,
    user: CurrentUser,
    plan: Plan,
    college_code: str | None,
    now: datetime,
) -> CheckoutOut:
    """A page where the founder pays the first month and allows the next ones."""
    amount_paise = plan.price_inr * 100
    still_open = await repository.find_open_subscription(
        alpha, user.user_id, plan.id.value, amount_paise, now + LINK_REUSE_MIN_LEFT
    )
    if still_open is not None:
        return CheckoutOut(order_id=still_open["subscription_id"],
                           payment_url=still_open["link_url"], comes_back=False)

    subscription_id = uuid.uuid4().hex
    await repository.add_subscription(
        alpha, subscription_id, user.user_id, plan.id.value, amount_paise, college_code, now
    )
    expires_at = now + LINK_LIFETIME
    try:
        # The provider needs to know each monthly price once. A new price gets a new entry, and
        # founders already on autopay keep the price they agreed to.
        provider_plan_id = await repository.get_provider_plan(alpha, plan.id.value, amount_paise)
        if provider_plan_id is None:
            provider_plan_id = await gateway.create_monthly_plan(
                f"Disha {plan.name}", amount_paise
            )
            await repository.add_provider_plan(
                alpha, plan.id.value, amount_paise, provider_plan_id, now
            )
        link = await gateway.create_subscription(provider_plan_id, AUTOPAY_MONTHS, expires_at)
    except PaymentError as exc:
        log.warning("autopay page not created", extra={"reason": str(exc)})
        raise _unavailable() from exc
    await repository.set_subscription_link(
        alpha, subscription_id, user.user_id, link.link_id, link.url, expires_at
    )
    log.info("autopay page created", extra={"plan": plan.id.value})
    return CheckoutOut(order_id=subscription_id, payment_url=link.url, comes_back=False)


# --- confirming a payment ---------------------------------------------------------------------


async def check_order(
    databases: Databases,
    gateway: PaymentGateway,
    user: CurrentUser,
    order_id: str,
    now: datetime | None = None,
) -> OrderOut:
    """Has the founder's own order been paid? Asks the provider when we don't know yet."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_mine(alpha, user.user_id, order_id)
    if row is None:
        return await _check_autopay(databases, gateway, user, order_id, now)
    if row["status"] != "paid" and row["link_id"] is not None:
        state = await _link_state(gateway, row["link_id"])
        if state.paid:
            await _confirm(alpha, state, now)
            row = await repository.get_mine(alpha, user.user_id, order_id) or row
    paid = row["status"] == "paid"
    return OrderOut(
        order_id=order_id,
        plan=row["plan"],
        tokens=int(row["tokens"]),
        autopay=False,
        status=OrderStatus.PAID if paid else OrderStatus.PENDING,
        payment_url=None if paid else row["link_url"],
        ends_at=row["plan_ends_at"],
    )


async def admin_check_payment(
    databases: Databases,
    gateway: PaymentGateway,
    user_id: str,
    order_id: str,
    now: datetime | None = None,
) -> PaymentCheck:
    """An admin's "Check with Razorpay" for one founder's order or autopay setup. Asks Razorpay
    and, if it was paid as the order says, records it the same way as the webhook and the
    founder's own check (_confirm, _confirm_month). It never starts a plan without a payment
    Razorpay confirms. 404 if the order is not this founder's."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    row = await repository.get_mine(alpha, user_id, order_id)
    if row is None:
        return await _admin_check_autopay(databases, gateway, user_id, order_id, now)
    if row["status"] == "paid":
        outcome = CheckOutcome.ALREADY_PAID
    elif row["link_id"] is None:  # the payment page was never made, so nothing can be paid
        outcome = CheckOutcome.NOT_PAID
    else:
        state = await _link_state(gateway, row["link_id"])
        outcome = await _confirm(alpha, state, now) if state.paid else CheckOutcome.NOT_PAID
        if outcome is CheckOutcome.NOW_PAID:
            row = await repository.get_mine(alpha, user_id, order_id) or row
    return PaymentCheck(order_id=order_id, autopay=False, outcome=outcome,
                        plan_ends_at=row["plan_ends_at"] if row["status"] == "paid" else None)


async def _admin_check_autopay(
    databases: Databases, gateway: PaymentGateway, user_id: str, subscription_id: str,
    now: datetime,
) -> PaymentCheck:
    alpha = databases.get("alpha")
    row = await repository.get_my_subscription(alpha, user_id, subscription_id)
    if row is None:
        raise ApiError(404, "not_found", "Order not found.")
    if row["status"] == "ended":
        outcome = CheckOutcome.ENDED
    elif row["provider_id"] is None:  # the autopay page was never made
        outcome = CheckOutcome.NOT_PAID
    else:
        state = await _subscription_state(gateway, row["provider_id"])
        outcome = await _confirm_month(alpha, state, now)
    ends_at = None
    if outcome in (CheckOutcome.NOW_PAID, CheckOutcome.ALREADY_PAID):
        ends_at = (await get_active(databases, user_id, now)).ends_at
    return PaymentCheck(order_id=subscription_id, autopay=True, outcome=outcome,
                        plan_ends_at=ends_at)


async def _link_state(gateway: PaymentGateway, link_id: str) -> PaymentState:
    """What the provider says about one payment page; 503 when it can't be asked."""
    try:
        return await gateway.get_link(link_id)
    except PaymentError as exc:
        log.warning("payment check failed", extra={"reason": str(exc)})
        raise _unavailable() from exc


async def _subscription_state(gateway: PaymentGateway, provider_id: str) -> PaymentState:
    """What the provider says about one autopay subscription; 503 when it can't be asked."""
    try:
        return await gateway.get_subscription(provider_id)
    except PaymentError as exc:
        log.warning("autopay check failed", extra={"reason": str(exc)})
        raise _unavailable() from exc


async def _check_autopay(
    databases: Databases, gateway: PaymentGateway, user: CurrentUser, order_id: str, now: datetime
) -> OrderOut:
    """The same check for an autopay subscription: has its first (or latest) month been paid?"""
    alpha = databases.get("alpha")
    row = await repository.get_my_subscription(alpha, user.user_id, order_id)
    if row is None:
        raise ApiError(404, "not_found", "Order not found.")
    if row["status"] != "ended" and row["provider_id"] is not None:
        state = await _subscription_state(gateway, row["provider_id"])
        await _confirm_month(alpha, state, now)
        row = await repository.get_my_subscription(alpha, user.user_id, order_id) or row
    paid = row["status"] == "active"
    ends_at = (await get_active(databases, user.user_id, now)).ends_at if paid else None
    return OrderOut(
        order_id=order_id,
        plan=row["plan"],
        tokens=0,
        autopay=True,
        status=OrderStatus.PAID if paid else OrderStatus.PENDING,
        payment_url=row["link_url"] if row["status"] == "created" else None,
        ends_at=ends_at,
    )


async def webhook(
    databases: Databases,
    gateway: PaymentGateway,
    body: bytes,
    signature: str,
    now: datetime | None = None,
) -> None:
    """A message from the provider. Anything not signed with our secret is refused (400)."""
    try:
        state = gateway.read_webhook(body, signature)
    except BadSignatureError as exc:
        log.warning("payment webhook rejected", extra={"reason": str(exc)})
        raise ApiError(400, "bad_webhook", "Invalid message.") from exc
    except PaymentError as exc:
        log.error("payment webhook unreadable")
        raise ApiError(400, "bad_webhook", "Invalid message.") from exc
    now = now or datetime.now(UTC)
    if isinstance(state, SubscriptionState):
        await _confirm_month(databases.get("alpha"), state, now)
    elif state is not None and state.paid:
        await _confirm(databases.get("alpha"), state, now)


async def _confirm(alpha: Database, state: PaymentState, now: datetime) -> CheckOutcome:
    """Start the plan, or add the tokens, if the payment matches our order. Safe to call many
    times. Returns what happened (the admin check shows it; the others ignore it)."""
    row = await repository.get(alpha, state.order_id)
    if row is None:
        log.error("payment for an unknown order")
        return CheckOutcome.DOES_NOT_MATCH
    if row["status"] == "paid":
        return CheckOutcome.ALREADY_PAID
    if (
        state.payment_id is None
        or state.link_id != row["link_id"]
        or state.amount_paise != int(row["amount_paise"])
        or state.currency != "INR"
    ):
        log.error("payment does not match its order", extra={"order_id": row["order_id"]})
        return CheckOutcome.DOES_NOT_MATCH
    if int(row["tokens"]) > 0:
        ends_at = add_months(now, plans.token_for_board(row["plan"]).valid_months)
    else:
        ends_at = plan_end(plans.get_plan(row["plan"]), now)
    try:
        counted = await repository.mark_paid(
            alpha, row["order_id"], state.payment_id, now, ends_at
        )
    except DuplicateRowError:  # this payment already paid for another order
        log.error("payment used twice", extra={"order_id": row["order_id"]})
        return CheckOutcome.DOES_NOT_MATCH
    if not counted:  # another call recorded it a moment ago
        return CheckOutcome.ALREADY_PAID
    log.info("payment received", extra={"plan": row["plan"], "tokens": int(row["tokens"])})
    return CheckOutcome.NOW_PAID


async def _confirm_month(
    alpha: Database, state: SubscriptionState, now: datetime
) -> CheckOutcome:
    """Save a paid month of an autopay plan, or note that autopay ended. Safe to call many
    times. Returns what happened (the admin check shows it; the others ignore it)."""
    row = await repository.get_by_provider_id(alpha, state.subscription_id)
    if row is None:
        log.error("message about an unknown subscription")
        return CheckOutcome.DOES_NOT_MATCH
    subscription_id = row["subscription_id"]
    if state.ended:
        if row["status"] != "ended":
            await repository.set_status(alpha, subscription_id, "ended")
            log.info("autopay ended", extra={"plan": row["plan"]})
        return CheckOutcome.ENDED
    if state.payment_id is None or state.paid_until is None:
        return CheckOutcome.NOT_PAID  # nothing paid yet
    if (
        row["user_id"] is None  # the account was removed
        or state.amount_paise != int(row["amount_paise"])
        or state.currency != "INR"
    ):
        log.error("autopay charge does not match", extra={"subscription_id": subscription_id})
        return CheckOutcome.DOES_NOT_MATCH
    is_new = await repository.add_month(
        alpha, uuid.uuid4().hex, row, state.payment_id, now, state.paid_until
    )
    # A repeated message must not switch autopay back on after the founder stopped it, but it
    # may finish a first payment that we saved only half of.
    if row["status"] == "created" or (is_new and row["status"] != "active"):
        await repository.set_status(alpha, subscription_id, "active")
    if is_new:
        log.info("autopay month received", extra={"plan": row["plan"]})
        return CheckOutcome.NOW_PAID
    # The month was saved before, but a first payment saved only half way was finished just now.
    return CheckOutcome.NOW_PAID if row["status"] == "created" else CheckOutcome.ALREADY_PAID


# --- stopping autopay -------------------------------------------------------------------------


async def cancel_autopay(
    databases: Databases, gateway: PaymentGateway, user: CurrentUser, now: datetime | None = None
) -> None:
    """Turn autopay off. No more charges; the plan runs until the month already paid ends."""
    now = now or datetime.now(UTC)
    alpha = databases.get("alpha")
    rows = [r for r in await repository.can_charge(alpha, user.user_id, now)
            if r["status"] == "active"]
    if not rows:
        raise ApiError(404, "not_found", "Autopay is not on.")
    for row in rows:
        await _cancel(alpha, gateway, row)


async def stop_autopay(
    databases: Databases, gateway: PaymentGateway | None, user_id: str, now: datetime
) -> None:
    """Make sure nothing can charge this founder again (the privacy feature, before deleting an
    account). Raises 503 when the provider can't confirm it."""
    alpha = databases.get("alpha")
    for row in await repository.can_charge(alpha, user_id, now):
        if gateway is None:
            raise _unavailable()
        await _cancel(alpha, gateway, row)


async def _cancel(alpha: Database, gateway: PaymentGateway, row: Row) -> None:
    try:
        await gateway.cancel_subscription(row["provider_id"])
    except PaymentError as exc:
        # It may be over already, for example when the founder stopped it in their UPI app.
        if not await _is_over(gateway, row["provider_id"]):
            log.error("autopay not cancelled", extra={"subscription_id": row["subscription_id"]})
            raise _unavailable() from exc
    await repository.set_status(alpha, row["subscription_id"], "ended")
    log.info("autopay turned off")


async def _is_over(gateway: PaymentGateway, provider_id: str) -> bool:
    try:
        return (await gateway.get_subscription(provider_id)).ended
    except PaymentError:
        return False


# --- spending tokens (called by quotas) ---------------------------------------------------------


async def take_token(
    alpha: Database, user_id: str, token_type: TokenType, now: datetime
) -> str | None:
    """Use one token, from the purchase that expires first. Returns that order's ID, to give the
    token back if the session fails; None when the founder has no such token."""
    board = plans.get_token(token_type).runs.value
    for _ in range(3):  # another request may take the last token of a purchase; look again
        order_id = await repository.next_token(alpha, user_id, board, now)
        if order_id is None:
            return None
        if await repository.use_token(alpha, user_id, order_id):
            return order_id
    return None


async def give_token_back(alpha: Database, user_id: str, order_id: str) -> None:
    await repository.give_token_back(alpha, user_id, order_id)
