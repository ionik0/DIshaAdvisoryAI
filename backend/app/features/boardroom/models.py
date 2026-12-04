"""Models for the boardroom."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.models import InputModel
from app.features.sessions.service import MAX_QUESTION_CHARS

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
]


class AskInput(InputModel):
    """POST /api/sessions/{chat_id}/ask."""

    question: Question = Field(examples=["Should I sell kulhad chai at ₹40 a cup in Bengaluru?"])


class StrategistPlan(BaseModel):
    """The Strategist's planning answer. Names are checked against the plan in code."""

    model_config = ConfigDict(extra="forbid")

    executives: list[str] = Field(default_factory=list, max_length=6)
    clarifying_question: str | None = Field(default=None, max_length=300)
