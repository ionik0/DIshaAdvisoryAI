"""Standardising step for raw values from datasets: one spelling for every industry, unit
and date. Anything that can't be mapped is refused, never guessed."""

from __future__ import annotations

from datetime import date

from app.core.vocab import UNITS, Industry

# Spellings found in datasets -> one industry. Lookups are by lower-case key.
_INDUSTRY_SYNONYMS: dict[str, Industry] = {
    **{industry.value: industry for industry in Industry},
    "agriculture": Industry.AGRITECH,
    "agri-tech": Industry.AGRITECH,
    "d2c": Industry.CONSUMER_BRANDS,
    "consumer goods": Industry.CONSUMER_BRANDS,
    "ecommerce": Industry.CONSUMER_BRANDS,
    "e-commerce": Industry.CONSUMER_BRANDS,
    "retail": Industry.CONSUMER_BRANDS,
    "education": Industry.EDTECH,
    "ed-tech": Industry.EDTECH,
    "financial services": Industry.FINTECH,
    "fin-tech": Industry.FINTECH,
    "food": Industry.FOOD_BEVERAGE,
    "food and beverage": Industry.FOOD_BEVERAGE,
    "restaurants": Industry.FOOD_BEVERAGE,
    "health": Industry.HEALTHTECH,
    "healthcare": Industry.HEALTHTECH,
    "health-tech": Industry.HEALTHTECH,
    "saas": Industry.SAAS_SOFTWARE,
    "software": Industry.SAAS_SOFTWARE,
    "it services": Industry.SERVICES,
    "professional services": Industry.SERVICES,
    "nonprofit": Industry.SOCIAL_IMPACT,
    "social enterprise": Industry.SOCIAL_IMPACT,
    "logistics and supply chain": Industry.LOGISTICS,
    "supply chain": Industry.LOGISTICS,
    "travel": Industry.TRAVEL_HOSPITALITY,
    "hospitality": Industry.TRAVEL_HOSPITALITY,
    "media": Industry.MEDIA_CONTENT,
    "entertainment": Industry.MEDIA_CONTENT,
}

_UNIT_SYNONYMS: dict[str, str] = {
    **{unit.lower(): unit for unit in UNITS},
    "rs": "INR", "rs.": "INR", "₹": "INR", "rupees": "INR",
    "$": "USD", "usd$": "USD", "dollars": "USD",
    "€": "EUR", "£": "GBP",
    "%": "percent", "pct": "percent",
    "x": "multiple",
}


def to_industry(raw: str) -> Industry:
    industry = _INDUSTRY_SYNONYMS.get(raw.strip().lower())
    if industry is None:
        raise ValueError(f"Unknown industry {raw!r}: add it to the synonyms or fix the data.")
    return industry


def to_unit(raw: str) -> str:
    unit = _UNIT_SYNONYMS.get(raw.strip().lower())
    if unit is None:
        raise ValueError(f"Non-standard unit {raw!r}.")
    return unit


def to_date(raw: str) -> date:
    """YYYY-MM-DD only. Other formats (05/01/2026) are ambiguous, so they are refused."""
    text = raw.strip()
    if len(text) != 10:
        raise ValueError(f"Date {raw!r} is not YYYY-MM-DD.")
    return date.fromisoformat(text)
