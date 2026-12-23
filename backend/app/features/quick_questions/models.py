"""Models for quick questions."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.core.models import InputModel
from app.features.sessions.service import MAX_QUESTION_CHARS

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
]


class QuickQuestionInput(InputModel):
    """POST /api/businesses/{business_id}/quick-questions."""

    question: Question = Field(examples=["Do I need GST registration to sell chai from a stall?"])


class CitationOut(BaseModel):
    """A source the answer cites. `url` is "" or an https address."""

    label: str
    name: str
    url: str


class QuickAnswerOut(BaseModel):
    """The answer. `kind`: "sources" (checked against Disha's knowledge base or trusted web
    sources, with their tags), "general" (nothing was found anywhere: general guidance with no
    numbers; show it with a "general guidance" label) or "fixed" (no checked answer could be
    made; this one did not use a quick task)."""

    kind: Literal["sources", "general", "fixed"]
    answer: str
    citations: list[CitationOut]
