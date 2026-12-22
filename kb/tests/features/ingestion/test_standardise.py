from datetime import date

import pytest

from app.core.vocab import Industry
from app.features.ingestion.standardise import to_date, to_industry, to_unit


def test_industry_synonyms_map_to_one_value() -> None:
    assert to_industry(" E-Commerce ") is Industry.CONSUMER_BRANDS
    assert to_industry("saas-software") is Industry.SAAS_SOFTWARE


def test_unknown_industry_is_refused() -> None:
    with pytest.raises(ValueError):
        to_industry("crypto")


def test_units_are_standardised() -> None:
    assert to_unit("₹") == "INR"
    assert to_unit("%") == "percent"
    with pytest.raises(ValueError):
        to_unit("lakh")


def test_only_iso_dates_are_accepted() -> None:
    assert to_date("2026-01-05") == date(2026, 1, 5)
    for raw in ("05/01/2026", "2026-1-5", "Jan 2026"):
        with pytest.raises(ValueError):
            to_date(raw)
