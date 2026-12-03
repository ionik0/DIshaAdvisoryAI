"""Models for memory: business facts the founder confirms before the board uses them."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.core.models import InputModel
from app.features.memory.config import FactKind


class FactStatus(StrEnum):
    PENDING = "pending"  # spotted in a question; waits for the founder
    CONFIRMED = "confirmed"  # used by the board
    REJECTED = "rejected"
    REPLACED = "replaced"  # an older confirmed value, kept for the record


class FactOut(BaseModel):
    fact_id: str
    kind: FactKind
    label: str
    value: str
    status: FactStatus
    created_at: datetime


class FactsOut(BaseModel):
    """GET /api/businesses/{business_id}/facts."""

    confirmed: list[FactOut]
    pending: list[FactOut]


class SetFactInput(InputModel):
    """The founder sets or corrects one fact. Checked against the fact's own limits."""

    value: str = Field(min_length=1, max_length=80)
