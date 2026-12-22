"""The number check: every important number in a verdict must come from the founder or the
calculators, never from the model (CLAUDE.md rule 19).

"Important" means money (₹ or Rs), percentages, and numbers of 100 or more or with decimals.
Small whole numbers ("3 steps", "2 weeks") are allowed: they are not facts about the business.

A benchmark figure the KB returned in the same session also passes, but only where its source
tag stands next to it: on the same line, at most TAG_WINDOW characters away (docs/BOARD.md,
"Quality rules"). An approximate (indicative) figure also needs "about" or "indicative" there.
The session's own source tags, such as "[Case Studies: Sample, Mar 2026]", are skipped when
looking for numbers, so the date in a tag is not taken for a fact.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal

# A number with optional Indian or Western thousands commas and decimals, such as 25,00,000 or 2.35.
_NUMBER = re.compile(r"(?<![\w.])(\d{1,3}(?:,\d{2,3})+|\d+)(\.\d+)?(?![\w])")
_MONEY_BEFORE = re.compile(r"(₹|rs\.?|inr)\s*$", re.IGNORECASE)
_APPROXIMATE = ("about", "indicative")

TAG_WINDOW = 120  # how far, in characters, a figure's tag may be from the number
# What may follow a tag's type and source name up to its "]": a date like ", Jan 2026" or
# " 2026", and the KB's repeat number like " (2)". Nothing else, so no other number can hide in
# a tag.
_TAG_END = re.compile(r"(?:,?\s*(?:[A-Za-z]{3,9}\.?\s+)?\d{4})?(?:\s*\(\d{1,2}\))?\]")


@dataclass(frozen=True)
class TaggedFigure:
    """A number that may be used only with its tag next to it."""

    value: Decimal
    tag: str  # matched without case, for example "[benchmark figures: damodaran"
    indicative: bool


def tag_stem(label: str) -> str:
    """The part of a KB tag that must be quoted, in lower case: its type and source name.
    "[Benchmark figures: Damodaran, Jan 2026]" -> "[benchmark figures: damodaran"."""
    label = label.rstrip("]")
    if "," in label:
        label = label[: label.rfind(",")]
    return label.lower()


def _mask_tags(text: str, stems: Iterable[str]) -> str:
    """The text with each known tag (and the date that ends it) replaced by spaces. Same length
    as the text, so positions still match."""
    lower = text.lower()
    chars = list(text)
    for stem in stems:
        start = lower.find(stem)
        while start != -1:
            end = start + len(stem)
            ending = _TAG_END.match(text, end)
            if ending:
                end = ending.end()
            chars[start:end] = " " * (end - start)
            start = lower.find(stem, end)
    return "".join(chars)


def _value(match: re.Match[str]) -> Decimal:
    """The matched number as an exact value, commas removed (the pattern only matches digits)."""
    return Decimal(match.group(1).replace(",", "") + (match.group(2) or "")).normalize()


def all_numbers(text: str) -> set[Decimal]:
    """Every number in the text."""
    return {_value(match) for match in _NUMBER.finditer(text)}


def _important(text: str) -> Iterator[re.Match[str]]:
    """Each money amount, percentage, and number that is 100 or more or has decimals."""
    for match in _NUMBER.finditer(text):
        before = text[max(0, match.start() - 4) : match.start()]
        after = text[match.end() : match.end() + 2]
        is_money = bool(_MONEY_BEFORE.search(before))
        is_percent = after.lstrip().startswith("%")
        if is_money or is_percent or _value(match) >= 100 or match.group(2):
            yield match


def important_numbers(text: str) -> set[Decimal]:
    """Money, percentages, and numbers that are 100 or more or have decimals."""
    return {_value(match) for match in _important(text)}


def _tagged_here(text: str, match: re.Match[str], figures: list[TaggedFigure]) -> bool:
    """True when this number is a figure whose tag is next to it (same line, close by)."""
    value = _value(match)
    candidates = [figure for figure in figures if figure.value == value]
    if not candidates:
        return False
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    if line_end == -1:
        line_end = len(text)
    start = max(line_start, match.start() - TAG_WINDOW)
    end = min(line_end, match.end() + TAG_WINDOW)
    nearby = text[start:end].lower()
    for figure in candidates:
        if figure.tag not in nearby:
            continue
        if figure.indicative and not any(word in nearby for word in _APPROXIMATE):
            continue
        return True
    return False


def unverified(
    text: str,
    sources: Iterable[str],
    figures: Iterable[TaggedFigure] = (),
    tags: Iterable[str] = (),
) -> list[str]:
    """Important numbers in `text` that appear in none of the `sources` and are not a tagged
    figure with its tag next to it, as plain strings. `tags` are the stems (tag_stem) of every
    KB tag of this session; numbers inside them are not checked."""
    allowed: set[Decimal] = set()
    for source in sources:
        allowed |= all_numbers(source)
    figure_list = list(figures)
    stems = {stem for stem in tags if stem} | {figure.tag for figure in figure_list if figure.tag}
    missing: set[Decimal] = set()
    for match in _important(_mask_tags(text, stems)):
        value = _value(match)
        if value in allowed or _tagged_here(text, match, figure_list):
            continue
        missing.add(value)
    return sorted(format(value, "f") for value in missing)
