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
    # Amazon Bedrock, India-only routing (paid plans, docs/ANSWERS.md row 136). The list price per
    # million tokens (the same on Bedrock's global endpoints as on Anthropic's own price list,
    # 2026-12-25) plus 10%, because regional endpoints, which keep data in India, are reported to
    # cost about 10% more and no official Mumbai price was found. Overestimating keeps the daily
    # spend limit on the safe side. Replace with the exact India prices from the AWS Bedrock
    # pricing page before going live (docs/BOARD.md, "Cost control").
    "in.anthropic.claude-sonnet-5": ModelPrice(  # list $2 / $10
        input_per_million_usd=Decimal("2.20"), output_per_million_usd=Decimal("11.00")
    ),
    "in.anthropic.claude-opus-5": ModelPrice(  # list $5 / $25
        input_per_million_usd=Decimal("5.50"), output_per_million_usd=Decimal("27.50")
    ),
    # Pro's standard models after its premium sessions (ANSWERS 143).
    "in.anthropic.claude-haiku-4-5-20251001-v1:0": ModelPrice(  # list $1 / $5
        input_per_million_usd=Decimal("1.10"), output_per_million_usd=Decimal("5.50")
    ),
}

# Costs are kept to a millionth of a dollar: one token of a cheap model costs less than a cent.
COST_PLACES = Decimal("0.000001")
