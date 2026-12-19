"""Models for usage: model prices and the tokens one session used."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ModelPrice(BaseModel):
    """What one model costs, in US dollars per million tokens (providers bill in dollars).
    Free-tier models cost 0."""

    model_config = ConfigDict(frozen=True)

    input_per_million_usd: Decimal = Field(ge=0, max_digits=8, decimal_places=4)
    output_per_million_usd: Decimal = Field(ge=0, max_digits=8, decimal_places=4)

    @property
    def is_free(self) -> bool:
        return self.input_per_million_usd == 0 and self.output_per_million_usd == 0


@dataclass
class ModelTotals:
    """Running totals for one model within one session (changed as calls finish)."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
