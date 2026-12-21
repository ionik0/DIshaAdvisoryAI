"""What goes into the KB: register entries, content items and benchmark figures.

Every field is strict (unknown fields rejected, fixed vocabularies, length limits), so
non-standard data is refused at the door instead of being stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.vocab import (
    CITIES,
    COUNTRIES,
    GLOBAL,
    UNITS,
    AgentRole,
    Collection,
    Industry,
    Plan,
    Refresh,
    TagType,
)

SourceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


# A content file's ID: "<collection folder>/<file name>", e.g. "about/02-consulting-model".
CONTENT_KEY = r"^[a-z0-9_]{1,40}/[a-z0-9_-]{1,79}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Source(_Strict):
    """One entry in the source register (K1). Nothing is loaded from a source not listed."""

    id: SourceId
    name: Annotated[Text, Field(max_length=200)]
    url: Annotated[str, StringConstraints(pattern=r"^https://", max_length=500)]
    licence: Annotated[Text, Field(max_length=200)]
    terms_checked_on: date
    reviewer: Annotated[Text, Field(max_length=100)]
    tag_type: TagType
    refresh: Refresh


def _check_geography(country: str | None, city: str | None) -> None:
    if country is not None and country not in COUNTRIES and country != GLOBAL:
        raise ValueError(f"country must be an ISO code such as IN, or {GLOBAL}")
    if city is not None and (city not in CITIES or country != "IN"):
        raise ValueError("city must be on the fixed list, with country IN")


class Item(_Strict):
    """One piece of content: a Markdown file's TOML header plus its text."""

    source: SourceId
    collection: Collection
    title: Annotated[Text, Field(max_length=300)]
    published_on: date
    valid_until: date | None = None
    country: str  # ISO code, or GLOBAL
    city: str | None = None
    industries: list[Industry] = Field(default=[], max_length=14)  # empty = every industry
    plans: list[Plan] = Field(default=[], max_length=5)  # empty = every plan
    agent_roles: list[AgentRole] = Field(default=[], max_length=6)  # empty = every agent
    draft: bool = False  # DRAFT content is never loaded (K2)
    text: Annotated[Text, Field(max_length=200_000)]
    # Set by files.read_item from the file's place in content/; never written in a header.
    key: str | None = Field(default=None, pattern=CONTENT_KEY)

    @model_validator(mode="after")
    def _check(self) -> Item:
        _check_geography(self.country, self.city)
        if self.valid_until is not None and self.valid_until <= self.published_on:
            raise ValueError("valid_until must be after published_on")
        return self


class Benchmark(_Strict):
    """One exact figure. Its ID is built from its fields, so it always has the agreed format."""

    source: SourceId
    industry: Industry | Literal["all"]  # "all": a figure for every industry
    metric: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,40}$")]
    value: Annotated[Decimal, Field(max_digits=18, decimal_places=4)]
    unit: str
    year: int = Field(ge=1990, le=2100)
    geography: str  # ISO code, or GLOBAL
    indicative: bool  # approximate or self-reported (K7)
    published_on: date
    valid_until: date | None = None

    @field_validator("unit")
    @classmethod
    def _unit(cls, unit: str) -> str:
        if unit not in UNITS:
            raise ValueError(f"unit must be one of {sorted(UNITS)}")
        return unit

    @model_validator(mode="after")
    def _check(self) -> Benchmark:
        _check_geography(self.geography, None)
        return self

    @property
    def benchmark_id(self) -> str:
        """bm_<source>_<year>_<geography>_<industry>_<metric>"""
        return "_".join(
            ("bm", self.source, str(self.year), self.geography.lower(), self.industry, self.metric)
        )


@dataclass(frozen=True)
class BatchResult:
    batch_id: str
    chunk_count: int
    benchmark_count: int
