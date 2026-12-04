"""The business facts the board remembers (docs/ANSWERS.md, row 57). To add one, add it to
FactKind, LABELS and (for numbers) NUMBER_LIMITS."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum


class FactKind(StrEnum):
    MONTHLY_REVENUE_INR = "monthly_revenue_inr"
    MONTHLY_EXPENSES_INR = "monthly_expenses_inr"
    CASH_INR = "cash_inr"
    PRICE_PER_UNIT_INR = "price_per_unit_inr"
    COST_PER_UNIT_INR = "cost_per_unit_inr"
    CUSTOMERS = "customers"
    PAYING_CUSTOMERS = "paying_customers"
    TEAM_SIZE = "team_size"
    TARGET_CUSTOMER = "target_customer"
    CITY = "city"


LABELS: dict[FactKind, str] = {
    FactKind.MONTHLY_REVENUE_INR: "Monthly revenue",
    FactKind.MONTHLY_EXPENSES_INR: "Monthly expenses",
    FactKind.CASH_INR: "Cash in bank",
    FactKind.PRICE_PER_UNIT_INR: "Price per unit",
    FactKind.COST_PER_UNIT_INR: "Cost per unit",
    FactKind.CUSTOMERS: "Customers",
    FactKind.PAYING_CUSTOMERS: "Paying customers",
    FactKind.TEAM_SIZE: "Team size",
    FactKind.TARGET_CUSTOMER: "Target customer",
    FactKind.CITY: "City",
}

# Number facts: (most allowed, decimals allowed). Money is in rupees with up to 2 decimals.
NUMBER_LIMITS: dict[FactKind, tuple[Decimal, int]] = {
    FactKind.MONTHLY_REVENUE_INR: (Decimal("9999999999999.99"), 2),
    FactKind.MONTHLY_EXPENSES_INR: (Decimal("9999999999999.99"), 2),
    FactKind.CASH_INR: (Decimal("9999999999999.99"), 2),
    FactKind.PRICE_PER_UNIT_INR: (Decimal("9999999999999.99"), 2),
    FactKind.COST_PER_UNIT_INR: (Decimal("9999999999999.99"), 2),
    FactKind.CUSTOMERS: (Decimal(10**10), 0),
    FactKind.PAYING_CUSTOMERS: (Decimal(10**10), 0),
    FactKind.TEAM_SIZE: (Decimal(1_000_000), 0),
}
MONEY_KINDS = frozenset(kind for kind in NUMBER_LIMITS if kind.value.endswith("_inr"))

MAX_TEXT_CHARS = 80  # target customer, city
MAX_PENDING_PER_BUSINESS = 30  # facts waiting for the founder; more are not added
MAX_FACTS_LISTED = 100  # pending + confirmed shown at once
