"""Usage settings: the price of every model the app may call.

A model that is not listed here can't be used: check_budget() refuses it (fail closed), so a
new model must get its price here first. Paid models are added only after the user's yes for
that API (CLAUDE.md rule 3); copy the price from the provider's own price page, never guess it.
"""

from __future__ import annotations

from decimal import Decimal

from app.features.usage.models import ModelPrice

_FREE = ModelPrice(input_per_million_usd=Decimal(0), output_per_million_usd=Decimal(0))

PRICES: dict[str, ModelPrice] = {
    # Groq free tier (Free plan): no money, but limited capacity (docs/BOARD.md).
    "openai/gpt-oss-120b": _FREE,
    "openai/gpt-oss-20b": _FREE,
}

# Costs are kept to a millionth of a dollar: one token of a cheap model costs less than a cent.
COST_PLACES = Decimal("0.000001")
