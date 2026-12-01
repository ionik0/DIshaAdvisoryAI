"""Models for the businesses feature."""

from __future__ import annotations

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints

from app.core.models import InputModel
from app.features.stages.service import FitWarning, StageId


class Industry(StrEnum):
    """Industries on the New Business form. Same short names the KB uses for "sector", so
    advice can be matched to the founder's industry. Labels are in config.py."""

    AGRITECH = "agritech"
    CONSUMER_BRANDS = "consumer-brands"
    EDTECH = "edtech"
    FINTECH = "fintech"
    FOOD_BEVERAGE = "food-beverage"
    HEALTHTECH = "healthtech"
    SAAS_SOFTWARE = "saas-software"
    SERVICES = "services"
    SOCIAL_IMPACT = "social-impact"
    MANUFACTURING = "manufacturing"
    LOGISTICS = "logistics"
    TRAVEL_HOSPITALITY = "travel-hospitality"
    MEDIA_CONTENT = "media-content"
    OTHER = "other"


class BusinessSize(StrEnum):
    """Business size on the New Business form."""

    SOLO = "solo"
    MICRO = "micro"
    SMALL = "small"
    MEDIUM = "medium"


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _no_control_chars(value: str) -> str:
    if _CONTROL_CHARS.search(value):
        raise ValueError("must not contain control characters")
    return value


BusinessName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=80),
    AfterValidator(_no_control_chars),
]


class BusinessInput(InputModel):
    """The New Business form. The stage is chosen once here and used by every session."""

    name: BusinessName = Field(examples=["Kulhad Co."])
    industry: Industry
    size: BusinessSize
    team_size: int = Field(ge=1, le=1_000_000, description="Including founders")
    stage: StageId
    # Optional numbers, used for the stage-fit warning. Whole rupees.
    capital_inr: int | None = Field(default=None, ge=0, le=10**15)
    users: int | None = Field(default=None, ge=0, le=10**10)
    paying_users: int | None = Field(default=None, ge=0, le=10**10)


class BusinessOut(BaseModel):
    """One business, as the API returns it."""

    business_id: str
    name: str
    industry: Industry
    size: BusinessSize
    team_size: int
    stage: StageId
    stage_name: str
    capital_inr: int | None
    users: int | None
    paying_users: int | None
    created_at: datetime


class CreatedBusiness(BaseModel):
    """What POST /api/businesses returns: the business, plus stage-fit warnings that never
    block creation."""

    business: BusinessOut
    warnings: list[FitWarning]


class Option(BaseModel):
    value: str
    label: str


class FormOptions(BaseModel):
    """Choices for the New Business form, so the frontend never keeps its own copy."""

    industries: list[Option]
    sizes: list[Option]
