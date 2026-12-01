"""Models for the consent feature."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StrictBool

from app.core.models import InputModel


def _must_be_true(value: bool) -> bool:
    if value is not True:
        raise ValueError("must be ticked (true)")
    return value


# A required checkbox: a real JSON boolean (StrictBool), and it must be true.
Ticked = Annotated[StrictBool, AfterValidator(_must_be_true)]


class ConsentNotice(BaseModel):
    """The text the founder agrees to. ``draft`` stays true until Disha approves the wording."""

    model_config = ConfigDict(frozen=True)

    version: str
    draft: bool
    storage: str
    disclaimer: str
    anonymised_use: str


class ConsentStatus(BaseModel):
    """What GET and POST /api/consent return."""

    notice: ConsentNotice
    accepted: bool  # true only for the current version of the text
    anonymised_use: bool  # false until the founder turns it on
    accepted_at: datetime | None


class ConsentInput(InputModel):
    """The founder's choices. The two required items must be ticked (exactly true); the
    anonymised-use choice is the founder's to make either way.

    Only a real JSON true counts as ticked. 1 or "true" is refused, so consent can't be given
    by something that only looks like true.
    """

    version: str = Field(min_length=1, max_length=20, examples=["2026-12-01"])
    accept_storage: Ticked
    accept_disclaimer: Ticked
    anonymised_use: StrictBool = False
