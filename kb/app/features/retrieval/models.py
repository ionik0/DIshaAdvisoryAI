"""Request and response of POST /retrieve (API contract in the KB plan).

Every field has limits and unknown fields are rejected (InputModel), so bad input gets a 422.
"""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.models import BUSINESS_ID, QUESTION, InputModel
from app.core.vocab import CITIES, COUNTRIES, AgentRole, BusinessSize, Industry, Plan


class Profile(InputModel):
    """The founder's business, used only to rank passages (never to filter them out)."""

    plan: Plan | None = None
    industry: Industry | None = None
    size: BusinessSize | None = None
    team_size: int | None = Field(default=None, ge=1, le=1_000_000)
    city: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, min_length=2, max_length=2)

    @field_validator("city")
    @classmethod
    def _known_city(cls, value: str | None) -> str | None:
        """Unknown cities are dropped, not rejected: the backend lets founders type any city."""
        if value is None:
            return None
        value = value.strip().lower()
        return value if value in CITIES else None

    @field_validator("country")
    @classmethod
    def _iso_country(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.upper()
        if value not in COUNTRIES:
            raise ValueError("must be an ISO 3166-1 alpha-2 code, e.g. IN")
        return value


class RetrieveRequest(InputModel):
    query: QUESTION
    agent_role: AgentRole | None  # must be sent; null = no agent (a quick question)
    business_id: str = Field(pattern=BUSINESS_ID)
    profile: Profile = Field(default_factory=Profile)
    top_k: int = Field(default=3, ge=1, le=5)
    include_private: bool = False
    include_benchmarks: bool = True



class Source(BaseModel):
    name: str
    url: str
    published: dt.date | None  # web pages may not say when they were published
    retrieved: dt.date | None = None  # web results only


class Passage(BaseModel):
    label: str
    chunk_id: str
    text: str
    score: float
    collection: str
    source: Source
    source_type: Literal["kb", "web"] = "kb"
    indicative: bool = False


class BenchmarkFigure(BaseModel):
    label: str
    benchmark_id: str
    industry: str
    metric: str
    value: str
    unit: str
    year: int
    source: str
    indicative: bool


class RetrieveResponse(BaseModel):
    request_id: str
    found: bool
    passages: list[Passage]
    benchmarks: list[BenchmarkFigure]
    total_tokens: int
