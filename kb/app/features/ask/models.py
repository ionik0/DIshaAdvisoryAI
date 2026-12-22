"""Request and response of POST /ask. Unknown fields are rejected (InputModel): bad input = 422."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field

from app.core.models import BUSINESS_ID, QUESTION, InputModel
from app.core.vocab import AgentRole
from app.features.retrieval.service import Profile


class AskRequest(InputModel):
    query: QUESTION
    business_id: str = Field(pattern=BUSINESS_ID)
    agent_role: AgentRole | None = None  # a quick question usually has no agent
    profile: Profile = Field(default_factory=Profile)
    include_private: bool = False



class Citation(BaseModel):
    label: str
    name: str
    url: str
    published: dt.date | None


class Usage(BaseModel):
    """Same names as the backend's usage feature (model, input and output tokens)."""

    model: str
    input_tokens: int
    output_tokens: int


class AskResponse(BaseModel):
    request_id: str
    answered: bool  # False only for the fixed reply
    # "sources": checked against KB or trusted web sources (tags on every sentence);
    # "general": nothing found anywhere, so general guidance with no numbers, rates or dates,
    # starting "The actual data for this isn't available anywhere right now..."; "fixed": the
    # answer failed its check, so a fixed reply is sent.
    kind: Literal["sources", "general", "fixed"]
    answer: str
    citations: list[Citation]  # the sources the answer cites
    usage: Usage | None  # None when no model call was made
