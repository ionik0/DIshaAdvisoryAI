"""Models for verdicts: the one answer the founder sees, in a strict shape (CLAUDE.md rule 19),
and the founder's Helpful or Wrong on it."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.models import InputModel

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]

MAX_ANSWER_CHARS = 6000  # the verdict shown to the founder: up to about 6 KB (docs/BOARD.md)


class VerdictKind(StrEnum):
    VIABLE = "viable"
    VIABLE_WITH_CONDITIONS = "viable_with_conditions"
    NOT_VIABLE = "not_viable"


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class NewFact(BaseModel):
    """A business fact the Strategist spotted in the founder's question. Memory checks it (the
    kind must be on the list, the value must be in the founder's own words) and saves it as
    pending until the founder confirms it."""

    model_config = ConfigDict(extra="forbid")

    kind: str = Field(max_length=40)
    value: str = Field(min_length=1, max_length=80)


class Verdict(BaseModel):
    """The Strategist's answer. Anything that doesn't match this exactly is refused."""

    model_config = ConfigDict(extra="forbid")

    verdict: VerdictKind
    answer: str = Field(min_length=1, max_length=MAX_ANSWER_CHARS)
    conditions: list[Short] = Field(default_factory=list, max_length=5)
    next_steps: list[Short] = Field(default_factory=list, max_length=5)
    risks: list[Short] = Field(default_factory=list, max_length=5)
    assumptions: list[Short] = Field(default_factory=list, max_length=5)
    pivots: list[Short] = Field(default_factory=list, max_length=3)  # only when asked
    follow_up: str | None = Field(default=None, max_length=300)
    confidence: Confidence
    # For memory (docs/ANSWERS.md, row 56): a short summary for later questions in this session,
    # and facts spotted in the question. Both ride on the same model call.
    summary: str = Field(default="", max_length=600)
    new_facts: list[NewFact] = Field(default_factory=list, max_length=10)


# --- Helpful or Wrong (feature 3) -------------------------------------------------------------


class FeedbackChoice(StrEnum):
    HELPFUL = "helpful"
    WRONG = "wrong"


# The KB takes notes of 1 to 500 characters (kb feedback/models.py). Spaces around it are
# dropped; a note of spaces only counts as no note.
FeedbackNote = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class FeedbackInput(InputModel):
    """POST /api/sessions/{chat_id}/verdicts/{verdict_id}/feedback."""

    verdict: FeedbackChoice
    note: FeedbackNote | None = None  # for example "this GST rate changed last month"


class FeedbackOut(BaseModel):
    """The founder's choice, as saved."""

    verdict_id: str
    feedback: FeedbackChoice


# --- A session's earlier answers, to show again ------------------------------------------------


class VerdictOut(BaseModel):
    """The parts of a stored verdict the founder sees. The summary and new facts are for
    memory only and are not sent (rule 24)."""

    verdict: VerdictKind
    answer: str
    conditions: list[str]
    next_steps: list[str]
    risks: list[str]
    assumptions: list[str]
    pivots: list[str]
    follow_up: str | None
    confidence: Confidence


class AnswerCalcOut(BaseModel):
    """One number worked out by code for an answer. The founder's own inputs are not sent."""

    name: str
    status: str  # "ok" or "cannot_compute"
    value: Decimal | None  # sent as text, never rounded
    unit: str
    formula: str
    message: str


class AnswerOut(BaseModel):
    """One answer of a session, to show it again: the verdict, who was on the board, the numbers
    worked out by code, and the founder's Helpful or Wrong (null: none yet). The frontend
    matches it to the board message by message_id.

    `verdict` is null only if the stored verdict can no longer be read (then the message text
    is shown alone). An answer copied into a branch has no agents or numbers: those stay with
    the original answer."""

    verdict_id: str
    message_id: str
    feedback: FeedbackChoice | None
    verdict: VerdictOut | None
    agents: list[str]
    calculations: list[AnswerCalcOut]
