"""Models for the boardroom."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core.models import InputModel
from app.features.plans.service import TokenType
from app.features.sessions.service import MAX_QUESTION_CHARS

Question = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_CHARS)
]


class AskInput(InputModel):
    """POST /api/sessions/{chat_id}/ask."""

    question: Question = Field(examples=["Should I sell kulhad chai at ₹40 a cup in Bengaluru?"])
    # Spend one bought token of this type instead of a session from the plan. The token's own
    # board answers. Never chosen for the founder: they must ask for it (docs/BOARD.md).
    use_token: TokenType | None = None


class StrategistPlan(BaseModel):
    """The Strategist's planning answer. Names are checked against the plan in code."""

    model_config = ConfigDict(extra="forbid")

    executives: list[str] = Field(default_factory=list, max_length=6)
    clarifying_question: str | None = Field(default=None, max_length=300)
    # The founder's question rewritten as one standalone question, using the chat for context
    # ("what about Delhi?" -> "GST registration rules for a SaaS startup in Delhi"). Sent to the
    # knowledge base, which never sees the chat (kb/CLAUDE.md). Planned within the same call.
    kb_query: str | None = Field(default=None, max_length=500)
