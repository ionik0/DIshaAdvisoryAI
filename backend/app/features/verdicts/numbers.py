"""The number check: every important number in a verdict must come from the founder or the
calculators, never from the model (CLAUDE.md rule 19).

"Important" means money (₹ or Rs), percentages, and numbers of 100 or more or with decimals.
Small whole numbers ("3 steps", "2 weeks") are allowed: they are not facts about the business.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import Decimal

# A number with optional Indian or Western thousands commas and decimals, such as 25,00,000 or 2.35.
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+)(\.\d+)?(?![\w])")
_MONEY_BEFORE = re.compile(r"(₹|rs\.?|inr)\s*$", re.IGNORECASE)


def _value(match: re.Match[str]) -> Decimal:
    """The matched number as an exact value, commas removed (the pattern only matches digits)."""
    return Decimal(match.group(1).replace(",", "") + (match.group(2) or "")).normalize()


def all_numbers(text: str) -> set[Decimal]:
    """Every number in the text."""
    return {_value(match) for match in _NUMBER.finditer(text)}


def important_numbers(text: str) -> set[Decimal]:
    """Money, percentages, and numbers that are 100 or more or have decimals."""
    found = set()
    for match in _NUMBER.finditer(text):
        value = _value(match)
        before = text[max(0, match.start() - 4) : match.start()]
        after = text[match.end() : match.end() + 2]
        is_money = bool(_MONEY_BEFORE.search(before))
        is_percent = after.lstrip().startswith("%")
        if is_money or is_percent or value >= 100 or match.group(2):
            found.add(value)
    return found


def unverified(text: str, sources: Iterable[str]) -> list[str]:
    """Important numbers in `text` that appear in none of the `sources`, as plain strings."""
    allowed: set[Decimal] = set()
    for source in sources:
        allowed |= all_numbers(source)
    missing = important_numbers(text) - allowed
    return sorted(format(value, "f") for value in missing)
