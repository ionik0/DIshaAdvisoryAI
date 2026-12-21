"""Requests and answers of the feedback endpoints."""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.core.models import BUSINESS_ID, UUID4, InputModel

MAX_PASSAGES = 10  # the KB passages one boardroom answer cites at most
SUMMARY_ROWS = 50

PassageId = Annotated[str, Field(pattern=UUID4)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class FeedbackRequest(InputModel):
    """The founder pressed Helpful or Wrong under an answer; the backend sends the KB passages
    that answer cited."""

    business_id: str = Field(pattern=BUSINESS_ID)
    chunk_ids: list[PassageId] = Field(min_length=1, max_length=MAX_PASSAGES)
    verdict: Literal["helpful", "wrong"]
    note: Note | None = None  # optional, e.g. "this rate changed last month"

    @field_validator("chunk_ids")
    @classmethod
    def _no_repeats(cls, ids: list[str]) -> list[str]:
        if len(set(ids)) != len(ids):
            raise ValueError("each passage may be listed once")
        return ids


class FeedbackResult(BaseModel):
    saved: int  # passages whose feedback was saved or changed


class PassageTotals(BaseModel):
    chunk_id: str
    source_id: str
    title: str
    helpful: int
    wrong: int
    updated_at: dt.datetime


class FeedbackSummary(BaseModel):
    """Shared Disha passages with the most Wrong answers first (at most 50). Counts only."""

    passages: list[PassageTotals]
