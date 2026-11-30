from decimal import Decimal as D

import pytest

from app.core.formatting import group_indian, inr


@pytest.mark.parametrize(
    ("number", "text"),
    [
        (0, "0"),
        (999, "999"),
        (1000, "1,000"),
        (100000, "1,00,000"),
        (2500000, "25,00,000"),
        (123456789, "12,34,56,789"),
        (-2500000, "-25,00,000"),
    ],
)
def test_group_indian(number, text):
    assert group_indian(number) == text


@pytest.mark.parametrize(
    ("amount", "text"),
    [
        (0, "₹0"),
        (2500000, "₹25,00,000"),
        (D("2345.5"), "₹2,345.50"),
        (D("2.345"), "₹2.35"),  # half up, not Python's default half-even (2.34)
        (D("2.675"), "₹2.68"),
        (D("999.999"), "₹1,000"),
        (D("-500"), "-₹500"),
    ],
)
def test_inr(amount, text):
    assert inr(amount) == text
