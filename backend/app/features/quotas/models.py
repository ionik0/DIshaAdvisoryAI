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
    QUICK_TASK = "quick_task"


class Reservation(BaseModel):
    """One unit taken for a request. Pass it back to refund() if the request fails on our side."""

    model_config = ConfigDict(frozen=True)

    user_id: str
    kind: Kind
    period_start: date | None  # None: the plan has no fixed limit for this kind
    fair_use_key: str | None  # None: no daily fair-use limit for this kind


class AllowanceOut(BaseModel):
    kind: Kind
    limit: int | None  # None: no fixed limit (fair use applies)
    used: int
    left: int | None
    refills_at: datetime | None


class FairUseOut(BaseModel):
    kind: Kind
    limit_per_day: int
    used_today: int


class UsageOut(BaseModel):
    """GET /api/quotas/me."""

    plan: PlanId
    allowances: list[AllowanceOut]
    fair_use: list[FairUseOut]
