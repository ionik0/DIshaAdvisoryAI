"""Models for quotas: what a founder has used and has left."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from app.features.plans.service import PlanId


class Kind(StrEnum):
    """Things a plan gives a fixed number of."""

    BOARD_SESSION = "board_session"
    DEEP_RESEARCH = "deep_research"
    CALL = "call"  # an included consultant call (consultant feature)


class Reservation(BaseModel):
    """One unit taken for a request. Pass it back to refund() if the request fails on our side."""

    model_config = ConfigDict(frozen=True)

    user_id: str
    kind: Kind
    # A date for Free, a moment for paid plans. None: no fixed limit, or a token was used.
    period_start: datetime | date | None
    token_order_id: str | None = None  # the token purchase this session was taken from
    fair_use_key: str | None = None  # None: no daily fair-use limit for this kind
    # True: the plan's premium sessions are used, so this one runs on standard models and takes
    # nothing from the allowance (Pro, docs/ANSWERS.md row 143). Fair use still counts it.
    standard: bool = False


class AllowanceOut(BaseModel):
    kind: Kind
    limit: int | None  # None: no fixed limit (fair use applies); includes carried_over
    used: int
    left: int | None
    refills_at: datetime | None
    carried_over: int = 0  # unused sessions from last month included in `limit` (Pro)
    # True: when `left` reaches 0, sessions go on with standard models (Pro).
    standard_after: bool = False


class FairUseOut(BaseModel):
    kind: Kind
    limit_per_day: int
    used_today: int


class UsageOut(BaseModel):
    """GET /api/quotas/me."""

    plan: PlanId
    plan_ends_at: datetime | None  # None on Free
    allowances: list[AllowanceOut]
    fair_use: list[FairUseOut]
