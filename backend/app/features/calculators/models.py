"""Pydantic models for the calculators: one input model per calculator and one shared result.

Inputs are per month, in rupees. Percentages are typed as whole numbers: 5 means 5%, never 0.05.
"""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Money = Annotated[Decimal, Field(ge=0, description="Rupees, 0 or more.")]
Percent = Annotated[Decimal, Field(ge=0, le=100, description="5 means 5%.")]
MarginPercent = Annotated[Decimal, Field(le=100, description="5 means 5%. Can be negative.")]
Count = Annotated[int, Field(ge=0)]


def _example(**values: object) -> ConfigDict:
    """Example body shown in Swagger's "Try it out"."""
    return ConfigDict(json_schema_extra={"examples": [values]})


# --- inputs ---------------------------------------------------------------------------------


class GrossMarginInput(BaseModel):
    """Revenue this month and the direct cost of what was sold (cost of goods)."""

    model_config = _example(revenue_inr=100000, cost_of_goods_inr=60000)

    revenue_inr: Money
    cost_of_goods_inr: Money


class UnitPriceInput(BaseModel):
    """Price of one unit and the variable cost of making or delivering it."""

    model_config = _example(price_per_unit_inr=500, variable_cost_per_unit_inr=350)

    price_per_unit_inr: Money
    variable_cost_per_unit_inr: Money


class BurnInput(BaseModel):
    """Total expenses and total revenue this month."""

    model_config = _example(monthly_expenses_inr=250000, monthly_revenue_inr=50000)

    monthly_expenses_inr: Money
    monthly_revenue_inr: Money


class RunwayInput(BurnInput):
    """Cash in the bank today, plus this month's expenses and revenue."""

    model_config = _example(
        cash_inr=1500000, monthly_expenses_inr=250000, monthly_revenue_inr=50000
    )

    cash_inr: Money


class BreakEvenInput(UnitPriceInput):
    """Fixed costs per month (rent, salaries), plus price and variable cost per unit."""

    model_config = _example(
        monthly_fixed_costs_inr=6200, price_per_unit_inr=500, variable_cost_per_unit_inr=350
    )

    monthly_fixed_costs_inr: Money


class CacInput(BaseModel):
    """Sales and marketing spend this month and the new customers it brought."""

    model_config = _example(sales_marketing_spend_inr=90000, new_customers=30)

    sales_marketing_spend_inr: Money
    new_customers: Count


class LtvInput(BaseModel):
    """Revenue per customer per month, gross margin %, and monthly churn % (customers lost)."""

    model_config = _example(
        revenue_per_customer_inr=1000, gross_margin_percent=40, monthly_churn_percent=4
    )

    revenue_per_customer_inr: Money
    gross_margin_percent: MarginPercent
    monthly_churn_percent: Percent


class LtvCacInput(LtvInput, CacInput):
    """Everything LTV and CAC need."""

    model_config = _example(
        revenue_per_customer_inr=1000,
        gross_margin_percent=40,
        monthly_churn_percent=4,
        sales_marketing_spend_inr=90000,
        new_customers=30,
    )


class CacPaybackInput(CacInput):
    """Everything CAC needs, plus revenue per customer per month and gross margin %."""

    model_config = _example(
        sales_marketing_spend_inr=90000,
        new_customers=30,
        revenue_per_customer_inr=1000,
        gross_margin_percent=40,
    )

    revenue_per_customer_inr: Money
    gross_margin_percent: MarginPercent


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
