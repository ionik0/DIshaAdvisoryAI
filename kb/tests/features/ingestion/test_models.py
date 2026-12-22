"""Strict content and benchmark models: non-standard data is refused, never stored."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from tests.features.ingestion.test_service import _benchmark, _item


def test_benchmark_id_has_the_agreed_format() -> None:
    assert _benchmark().benchmark_id == "bm_disha-website_2026_in_saas-software_gross-margin"


@pytest.mark.parametrize("unit", ["Rs", "rupees", "%", "lakh", ""])
def test_non_standard_units_are_rejected(unit: str) -> None:
    with pytest.raises(ValidationError):
        _benchmark(unit=unit)


def test_money_figures_need_a_currency_code() -> None:
    assert _benchmark(unit="INR", value=Decimal("150000")).unit == "INR"


@pytest.mark.parametrize("changes", [
    {"country": "India"},
    {"country": "IN", "city": "Bangalore"},
    {"country": "US", "city": "mumbai"},
    {"industries": ["software"]},
    {"plans": ["premium"]},
    {"agent_roles": ["strategist"]},
    {"valid_until": date(2026, 1, 1)},
    {"unexpected": 1},
])
def test_non_standard_items_are_rejected(changes: dict) -> None:
    with pytest.raises(ValidationError):
        _item(**changes)


def test_standard_item_is_accepted() -> None:
    item = _item(city="bengaluru", industries=["fintech"], agent_roles=["cco", "cmo"])
    assert item.city == "bengaluru"


@pytest.mark.parametrize("written", ["09/12/2026", "9 Dec 2026", "2026/12/09", "2026-13-01"])
def test_only_iso_dates_are_accepted(written: str) -> None:
    with pytest.raises(ValidationError):
        _item(published_on=written)
    with pytest.raises(ValidationError):
        _benchmark(published_on=written)
