"""Models for verdicts: the one answer the founder sees, in a strict shape (CLAUDE.md rule 19)."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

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
