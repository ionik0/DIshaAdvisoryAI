"""The figure list (content/datasets.toml): which series to fetch from which source, and how
each becomes a benchmark. Adding a figure is one entry here, not code."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

from app.core.vocab import Industry

ROW = r"^[a-z0-9_]{1,60}=[A-Za-z0-9 &()+,.'-]{1,100}$"
"""A table line: field name, '=', the exact text in that field (safe characters only)."""


class Figure(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,62}$")]
    series: Annotated[str, StringConstraints(min_length=1, max_length=60)]  # the provider's code
    metric: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{1,40}$")]
    unit: str  # checked by the Benchmark model (one of UNITS)
    low: Decimal  # the normal range: a value outside it waits for a person (ANSWERS 130)
    high: Decimal
    industry: Industry | Literal["all"]
    geography: str  # ISO country code or GLOBAL, checked by the Benchmark model
    indicative: bool = False  # estimates and modelled values (K7)
    # One line of a table, "field=value" (data.gov.in tables); None for plain series.
    row: Annotated[str, StringConstraints(pattern=ROW)] | None = None

    @model_validator(mode="after")
    def _range(self) -> Figure:
        if self.low >= self.high:
            raise ValueError("low must be below high")
        return self

    @property
    def key(self) -> tuple[str, str, str, str | None]:
        return (self.source, self.series, self.geography, self.row)
