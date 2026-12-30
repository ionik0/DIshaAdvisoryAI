"""Models for billing: buying a plan or tokens, and the plan a founder is on."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.models import InputModel
from app.features.billing.config import COLLEGE_CODE_PATTERN
from app.features.plans.service import Plan, PlanId, TokenType


class OrderStatus(StrEnum):
    PENDING = "pending"  # not paid yet
    PAID = "paid"


class BuyInput(InputModel):
    """POST /api/billing/orders. No price here: the server decides it (rule 25)."""

    plan: PlanId
    # Which partner college the founder comes from, if any. Recorded only; it changes no price.
    college_code: str | None = Field(default=None, max_length=20, pattern=COLLEGE_CODE_PATTERN)
    # Must be true to buy while another paid plan is running: the new plan replaces it.
    replace_current: bool = False


class BuyTokensInput(InputModel):
    """POST /api/billing/tokens. One token, or the bundle of 5 for the price of 4.5."""

    token: TokenType
    quantity: Literal[1, 5] = 1


class CheckoutOut(BaseModel):
    order_id: str
    payment_url: str  # Razorpay's page
    # Autopay pages don't send the founder back to us, so open them in a new tab.
    comes_back: bool


class OrderOut(BaseModel):
    order_id: str
    plan: PlanId  # the plan bought, or the board the tokens run
    tokens: int  # 0 when a plan was bought
    autopay: bool
    status: OrderStatus
    payment_url: str | None  # only while not paid
    ends_at: datetime | None  # set once paid


class TokensLeft(BaseModel):
    token: TokenType
    name: str
    left: int
    first_ends_at: datetime  # when the oldest of them expires


class MyPlanOut(BaseModel):
    """GET /api/billing/me."""

    plan: PlanId
    plan_name: str
    ends_at: datetime | None  # None on Free
    autopay: bool  # true: the next month is charged by itself at ends_at
    tokens: list[TokensLeft]
    on_sale: list[PlanId]  # what can be bought here now; empty when payments are off
    tokens_on_sale: list[TokenType]


class PlanCount(BaseModel):
    """Admin overview: one paid plan, or one token board."""

    plan: PlanId
    plan_name: str  # from the plan catalogue, so the admin site needs no copy of it
    kind: Literal["plan", "tokens"]
    on_it_now: int  # founders on this plan right now (0 for tokens)
    founders: int  # founders who ever bought it
    purchases: int  # paid purchases (each paid month of Pro monthly counts once)
    tokens: int  # tokens bought (0 for plans)


class PaymentRecord(BaseModel):
    """Admin founder page: one purchase, paid or still waiting. Amounts in rupees from our own
    records (paise / 100), never from the payment provider."""

    order_id: str
    plan: PlanId  # the plan, or the board the tokens run
    tokens: int  # 0 for a plan
    amount_inr: Decimal
    status: OrderStatus
    autopay: bool  # a month charged by autopay
    created_at: datetime
    paid_at: datetime | None
    plan_ends_at: datetime | None


class AutopayRecord(BaseModel):
    """Admin founder page: one Pro monthly autopay setup. Its paid months are in `payments`; a
    first month Razorpay took but we missed shows only here, as "created"."""

    subscription_id: str
    plan: PlanId
    amount_inr: Decimal  # each month
    status: Literal["created", "active", "ended"]  # created: no month received yet
    created_at: datetime


class CheckOutcome(StrEnum):
    """What "Check with Razorpay" found (admin)."""

    ALREADY_PAID = "already_paid"  # we had it already; nothing changed
    NOW_PAID = "now_paid"  # Razorpay had the payment; the plan, month or tokens are now on
    NOT_PAID = "not_paid"  # Razorpay has no payment for it
    DOES_NOT_MATCH = "does_not_match"  # paid, but not as the order says; nothing changed (logged)
    ENDED = "ended"  # an autopay setup that has ended


class PaymentCheck(BaseModel):
    """The answer to an admin's "Check with Razorpay". Never holds a payment link."""

    order_id: str  # the order or autopay setup checked
    autopay: bool
    outcome: CheckOutcome
    plan_ends_at: datetime | None  # when the plan or tokens end, once paid


class FounderBilling(BaseModel):
    """Admin founder page: the plan, its end date, autopay, tokens and the last payments."""

    plan: PlanId
    plan_name: str
    started_at: datetime | None
    ends_at: datetime | None  # the "due date"; None on Free
    autopay: bool
    tokens: list[TokensLeft]
    payments: list[PaymentRecord]
    autopay_setups: list[AutopayRecord]


class ActivePlan(BaseModel):
    """The plan a founder is on now. started_at and ends_at are None on Free. On Pro monthly they
    are the current paid month."""

    model_config = ConfigDict(frozen=True)

    plan: Plan
    started_at: datetime | None = None
    ends_at: datetime | None = None
