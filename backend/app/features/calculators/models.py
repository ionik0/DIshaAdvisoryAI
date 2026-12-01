"""Pydantic models for the calculators: one input model per calculator and one shared result.

Inputs are per month, in rupees. Percentages are typed as whole numbers: 5 means 5%, never 0.05.
Every number has limits far above any real startup's numbers, so no input can overflow the maths.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, Field

from app.core.models import InputModel

# Rupees with at most 2 decimals (paise) and 13 whole digits: below ₹10 lakh crore.
Money = Annotated[Decimal, Field(ge=0, max_digits=15, decimal_places=2)]
# 5 means 5%. At most 2 decimals.
Percent = Annotated[Decimal, Field(ge=0, le=100, decimal_places=2)]
# Like Percent, but a margin can be negative (costs above revenue).
MarginPercent = Annotated[Decimal, Field(ge=-10_000, le=100, decimal_places=2)]
# Whole number of customers, up to 100 crore.
Count = Annotated[int, Field(ge=0, le=1_000_000_000)]


# --- inputs (one per calculator; ``examples`` fill Swagger's "Try it out") -------------------


class GrossMarginInput(InputModel):
    """Revenue this month and the direct cost of what was sold (cost of goods)."""

    revenue_inr: Money = Field(examples=[100000])
    cost_of_goods_inr: Money = Field(examples=[60000])


class UnitPriceInput(InputModel):
    """Price of one unit and the variable cost of making or delivering it."""

    price_per_unit_inr: Money = Field(examples=[500])
    variable_cost_per_unit_inr: Money = Field(examples=[350])


class BurnInput(InputModel):
    """Total expenses and total revenue this month."""

    monthly_expenses_inr: Money = Field(examples=[250000])
    monthly_revenue_inr: Money = Field(examples=[50000])


class RunwayInput(InputModel):
    """Cash in the bank today, plus this month's expenses and revenue."""

    cash_inr: Money = Field(examples=[1500000])
    monthly_expenses_inr: Money = Field(examples=[250000])
    monthly_revenue_inr: Money = Field(examples=[50000])


class BreakEvenInput(InputModel):
    """Fixed costs per month (rent, salaries), plus price and variable cost per unit."""

    monthly_fixed_costs_inr: Money = Field(examples=[6200])
    price_per_unit_inr: Money = Field(examples=[500])
    variable_cost_per_unit_inr: Money = Field(examples=[350])


class CacInput(InputModel):
    """Sales and marketing spend this month and the new customers it brought."""

    sales_marketing_spend_inr: Money = Field(examples=[90000])
    new_customers: Count = Field(examples=[30])


class LtvInput(InputModel):
    """Revenue per customer per month, gross margin %, and monthly churn % (customers lost)."""

    revenue_per_customer_inr: Money = Field(examples=[1000])
    gross_margin_percent: MarginPercent = Field(examples=[40])
    monthly_churn_percent: Percent = Field(examples=[4])


class LtvCacInput(InputModel):
    """Everything LTV and CAC need."""

    revenue_per_customer_inr: Money = Field(examples=[1000])
    gross_margin_percent: MarginPercent = Field(examples=[40])
    monthly_churn_percent: Percent = Field(examples=[4])
    sales_marketing_spend_inr: Money = Field(examples=[90000])
    new_customers: Count = Field(examples=[30])


class CacPaybackInput(InputModel):
    """Everything CAC needs, plus revenue per customer per month and gross margin %."""

    sales_marketing_spend_inr: Money = Field(examples=[90000])
    new_customers: Count = Field(examples=[30])
    revenue_per_customer_inr: Money = Field(examples=[1000])
    gross_margin_percent: MarginPercent = Field(examples=[40])


# --- result ---------------------------------------------------------------------------------


class Status(StrEnum):
    OK = "ok"
    CANNOT_COMPUTE = "cannot_compute"  # a normal answer, with the reason; nothing is guessed


class Reason(StrEnum):
    """Why a result can't be calculated."""

    NO_REVENUE = "no_revenue"
    NOT_BURNING = "not_burning"
    NEGATIVE_MARGIN = "negative_margin"
    ZERO_MARGIN = "zero_margin"
    NO_NEW_CUSTOMERS = "no_new_customers"
    ZERO_CHURN = "zero_churn"  # ask the founder for an expected churn
    ZERO_CAC = "zero_cac"


class Unit(StrEnum):
    INR = "inr"
    PERCENT = "percent"  # 5 means 5%
    MONTHS = "months"
    UNITS = "units"
    RATIO = "ratio"


class CalcResult(BaseModel):
    """Same shape for every calculator. Agents quote ``value`` and ``message``; never redo them."""

    name: str
    status: Status
    value: Decimal | None  # None when status is cannot_compute
    unit: Unit
    formula: str
    inputs: dict[str, Decimal | int]
    reason: Reason | None = None
    message: str
