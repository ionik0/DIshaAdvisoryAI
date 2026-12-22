"""Models for billing: buying a plan or tokens, and the plan a founder is on."""

from __future__ import annotations

from datetime import datetime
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


class ActivePlan(BaseModel):
    """The plan a founder is on now. started_at and ends_at are None on Free. On Pro monthly they
    are the current paid month."""

    model_config = ConfigDict(frozen=True)

    plan: Plan
    started_at: datetime | None = None
    ends_at: datetime | None = None
