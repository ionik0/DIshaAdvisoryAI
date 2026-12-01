"""Number formatting shared by features: Indian digit grouping and rupee amounts.

Used by stages (fit warnings) and calculators (result messages). Example: 2500000 -> ₹25,00,000.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Context, Decimal

_PAISA = Decimal("0.01")
# Rounding works on up to 50 digits, so even the largest allowed amount never overflows.
_WIDE = Context(prec=50)


def group_indian(number: int) -> str:
    """Group digits the Indian way: 2500000 -> 25,00,000. A minus sign is kept."""
    if number < 0:
        return "-" + group_indian(-number)
    digits = str(number)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups) + "," + tail


def inr(amount: Decimal | int) -> str:
    """Rupee amount for messages: ₹25,00,000, or ₹2,345.50 when there are paise.

    Rounds half up to the paisa first, so 2.345 shows as ₹2.35.
    """
    value = Decimal(amount).quantize(_PAISA, rounding=ROUND_HALF_UP, context=_WIDE)
    sign = "-" if value < 0 else ""
    value = value.copy_abs()
    rupees = int(value)
    paise = int((value - rupees) * 100)
    text = f"{sign}₹{group_indian(rupees)}"
    return f"{text}.{paise:02d}" if paise else text
