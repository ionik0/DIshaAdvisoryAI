"""Calculators: all money maths for the boardroom (rule 19). Only entry point for other features.

Agents call these and quote the result; the model never does the maths itself.
Rules (docs/DECISIONS.md, "Calculator rules"):
- Inputs are per month, in rupees. Percentages are typed as whole numbers: 5 means 5%.
- Maths runs on exact values; only the final result is rounded.
- Results round half up to 2 decimals (2.345 -> 2.35). Break-even units round up (41.3 -> 42).
- When a result would be meaningless (0% churn, negative margin, no revenue, ...), it says it
  can't be calculated and why. Nothing is guessed.
- Only maths: no "good" or "bad" thresholds. Those are advice and belong in the KB.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from pydantic import BaseModel

from app.core.formatting import group_indian, inr
from app.features.calculators.models import (
    BreakEvenInput,
    BurnInput,
    CacInput,
    CacPaybackInput,
    CalcResult,
    GrossMarginInput,
    LtvCacInput,
    LtvInput,
    Reason,
    RunwayInput,
    Status,
    Unit,
    UnitPriceInput,
)

__all__ = [
    "BreakEvenInput",
    "BurnInput",
    "CacInput",
    "CacPaybackInput",
    "CalcResult",
    "GrossMarginInput",
    "LtvCacInput",
    "LtvInput",
    "Reason",
    "RunwayInput",
    "Status",
    "Unit",
    "UnitPriceInput",
    "break_even_revenue",
    "break_even_units",
    "burn_rate",
    "cac",
    "cac_payback",
    "contribution_per_unit",
    "gross_margin",
    "ltv",
    "ltv_to_cac",
    "runway",
]

_HUNDRED = Decimal(100)
_CENT = Decimal("0.01")
_WHOLE = Decimal(1)


# --- building results -----------------------------------------------------------------------


class _CannotCompute(Exception):
    """A shared step found that the result would be meaningless."""

    def __init__(self, reason: Reason, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


@dataclass(frozen=True)
class _Calculator:
    """Name, unit and formula of one calculator. Builds its results."""

    name: str
    unit: Unit
    formula: str

    def ok(self, data: BaseModel, value: Decimal, message: str) -> CalcResult:
        return CalcResult(
            name=self.name,
            status=Status.OK,
            value=value,
            unit=self.unit,
            formula=self.formula,
            inputs=data.model_dump(),
            message=message,
        )

    def cannot(self, data: BaseModel, reason: Reason, message: str) -> CalcResult:
        return CalcResult(
            name=self.name,
            status=Status.CANNOT_COMPUTE,
            value=None,
            unit=self.unit,
            formula=self.formula,
            inputs=data.model_dump(),
            reason=reason,
            message=message,
        )


_GROSS_MARGIN = _Calculator(
    "gross_margin", Unit.PERCENT, "(revenue_inr - cost_of_goods_inr) / revenue_inr * 100"
)
_CONTRIBUTION = _Calculator(
    "contribution_per_unit", Unit.INR, "price_per_unit_inr - variable_cost_per_unit_inr"
)
_BURN = _Calculator(
    "burn_rate", Unit.INR, "monthly_expenses_inr - monthly_revenue_inr, or 0 if that is negative"
)
_RUNWAY = _Calculator(
    "runway", Unit.MONTHS, "cash_inr / (monthly_expenses_inr - monthly_revenue_inr)"
)
_BREAK_EVEN_UNITS = _Calculator(
    "break_even_units",
    Unit.UNITS,
    "monthly_fixed_costs_inr / (price_per_unit_inr - variable_cost_per_unit_inr), rounded up",
)
_BREAK_EVEN_REVENUE = _Calculator(
    "break_even_revenue", Unit.INR, "break-even units * price_per_unit_inr"
)
_CAC = _Calculator("cac", Unit.INR, "sales_marketing_spend_inr / new_customers")
_LTV = _Calculator(
    "ltv", Unit.INR, "revenue_per_customer_inr * gross_margin_percent / monthly_churn_percent"
)
_LTV_TO_CAC = _Calculator("ltv_to_cac", Unit.RATIO, "LTV / CAC")
_CAC_PAYBACK = _Calculator(
    "cac_payback", Unit.MONTHS, "CAC / (revenue_per_customer_inr * gross_margin_percent / 100)"
)


# --- rounding and display -------------------------------------------------------------------


def _round2(value: Decimal) -> Decimal:
    """Round half up to 2 decimals: 2.345 -> 2.35 (Python's default would give 2.34)."""
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _round_up(value: Decimal) -> Decimal:
    """Round up to a whole number: 41.3 -> 42."""
    return value.quantize(_WHOLE, rounding=ROUND_CEILING)


def _plain(value: Decimal) -> str:
    """Number for messages, without trailing zeros: 7.50 -> 7.5, 40.00 -> 40."""
    text = f"{_round2(value):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


# --- shared steps (exact values, not rounded) -----------------------------------------------


def _burn(data: BurnInput) -> Decimal:
    return data.monthly_expenses_inr - data.monthly_revenue_inr


def _break_even_units(data: BreakEvenInput) -> Decimal:
    per_unit = data.price_per_unit_inr - data.variable_cost_per_unit_inr
    if per_unit < 0:
        raise _CannotCompute(
            Reason.NEGATIVE_MARGIN,
            "Break-even can't be calculated: each unit sells for less than it costs, "
            "so more sales means bigger losses.",
        )
    if per_unit == 0:
        raise _CannotCompute(
            Reason.ZERO_MARGIN,
            "Break-even can't be calculated: each unit sells for exactly what it costs, "
            "so sales never cover fixed costs.",
        )
    return _round_up(data.monthly_fixed_costs_inr / per_unit)


def _cac(data: CacInput) -> Decimal:
    if data.new_customers == 0:
        raise _CannotCompute(
            Reason.NO_NEW_CUSTOMERS,
            "CAC can't be calculated because there were 0 new customers this month.",
        )
    return data.sales_marketing_spend_inr / data.new_customers


def _ltv(data: LtvInput) -> Decimal:
    if data.gross_margin_percent < 0:
        raise _CannotCompute(
            Reason.NEGATIVE_MARGIN,
            "LTV can't be calculated because gross margin is negative: "
            "each customer costs more than they bring in.",
        )
    if data.monthly_churn_percent == 0:
        raise _CannotCompute(
            Reason.ZERO_CHURN,
            "LTV can't be calculated with 0% churn, because no customer would ever leave. "
            "Ask the founder for an expected monthly churn.",
        )
    return data.revenue_per_customer_inr * data.gross_margin_percent / data.monthly_churn_percent


# --- calculators ----------------------------------------------------------------------------


def gross_margin(data: GrossMarginInput) -> CalcResult:
    """Share of revenue left after the direct cost of what was sold. Can be negative."""
    if data.revenue_inr == 0:
        return _GROSS_MARGIN.cannot(
            data, Reason.NO_REVENUE, "Gross margin can't be calculated because revenue is ₹0."
        )
    value = _round2((data.revenue_inr - data.cost_of_goods_inr) / data.revenue_inr * _HUNDRED)
    message = f"Gross margin is {_plain(value)}%."
    if value < 0:
        message += " Cost of goods is more than revenue, so sales lose money."
    return _GROSS_MARGIN.ok(data, value, message)


def contribution_per_unit(data: UnitPriceInput) -> CalcResult:
    """What one unit adds towards fixed costs. Negative when it costs more than its price."""
    value = _round2(data.price_per_unit_inr - data.variable_cost_per_unit_inr)
    if value < 0:
        message = f"Each unit loses {inr(-value)}: variable cost is more than the price."
    else:
        message = f"Each unit adds {inr(value)} towards fixed costs."
    return _CONTRIBUTION.ok(data, value, message)


def burn_rate(data: BurnInput) -> CalcResult:
    """Cash lost per month. 0 when revenue covers expenses."""
    burn = _burn(data)
    if burn > 0:
        value = _round2(burn)
        return _BURN.ok(data, value, f"Burn rate is {inr(value)} a month.")
    if burn < 0:
        message = f"Not burning cash: revenue is {inr(-burn)} a month more than expenses."
    else:
        message = "Not burning cash: revenue equals expenses."
    return _BURN.ok(data, _round2(Decimal(0)), message)


def runway(data: RunwayInput) -> CalcResult:
    """Months until cash runs out at the current burn rate."""
    burn = _burn(data)
    if burn <= 0:
        return _RUNWAY.cannot(
            data,
            Reason.NOT_BURNING,
            "Runway has no limit at these numbers: revenue covers expenses, "
            "so cash is not going down.",
        )
    value = _round2(data.cash_inr / burn)
    return _RUNWAY.ok(
        data,
        value,
        f"Runway is {_plain(value)} months: {inr(data.cash_inr)} cash "
        f"at a burn of {inr(burn)} a month.",
    )


def break_even_units(data: BreakEvenInput) -> CalcResult:
    """Units to sell each month to cover fixed costs. Always rounded up to a whole unit."""
    try:
        units = _break_even_units(data)
    except _CannotCompute as exc:
        return _BREAK_EVEN_UNITS.cannot(data, exc.reason, exc.message)
    return _BREAK_EVEN_UNITS.ok(
        data, units, f"Break-even is {group_indian(int(units))} units a month."
    )


def break_even_revenue(data: BreakEvenInput) -> CalcResult:
    """Revenue per month at break-even: break-even units (rounded up) times the price."""
    try:
        units = _break_even_units(data)
    except _CannotCompute as exc:
        return _BREAK_EVEN_REVENUE.cannot(data, exc.reason, exc.message)
    value = _round2(units * data.price_per_unit_inr)
    return _BREAK_EVEN_REVENUE.ok(
        data,
        value,
        f"Break-even revenue is {inr(value)} a month "
        f"({group_indian(int(units))} units at {inr(data.price_per_unit_inr)}).",
    )


def cac(data: CacInput) -> CalcResult:
    """Customer acquisition cost: what it cost to win one new customer this month."""
    try:
        exact = _cac(data)
    except _CannotCompute as exc:
        return _CAC.cannot(data, exc.reason, exc.message)
    value = _round2(exact)
    return _CAC.ok(data, value, f"CAC is {inr(value)} per new customer.")


def ltv(data: LtvInput) -> CalcResult:
    """Lifetime value: the gross margin one customer brings in before they leave."""
    try:
        exact = _ltv(data)
    except _CannotCompute as exc:
        return _LTV.cannot(data, exc.reason, exc.message)
    value = _round2(exact)
    return _LTV.ok(data, value, f"LTV is {inr(value)} per customer.")


def ltv_to_cac(data: LtvCacInput) -> CalcResult:
    """LTV divided by CAC, both worked out here from the raw inputs."""
    try:
        ltv_exact = _ltv(data)
        cac_exact = _cac(data)
    except _CannotCompute as exc:
        return _LTV_TO_CAC.cannot(data, exc.reason, exc.message)
    if cac_exact == 0:
        return _LTV_TO_CAC.cannot(
            data,
            Reason.ZERO_CAC,
            "LTV:CAC can't be calculated because CAC is ₹0 (no sales and marketing spend).",
        )
    value = _round2(ltv_exact / cac_exact)
    return _LTV_TO_CAC.ok(
        data,
        value,
        f"LTV:CAC is {_plain(value)} (LTV {inr(ltv_exact)}, CAC {inr(cac_exact)}).",
    )


def cac_payback(data: CacPaybackInput) -> CalcResult:
    """Months of gross margin from one customer needed to earn back their CAC."""
    try:
        cac_exact = _cac(data)
    except _CannotCompute as exc:
        return _CAC_PAYBACK.cannot(data, exc.reason, exc.message)
    if data.gross_margin_percent < 0:
        return _CAC_PAYBACK.cannot(
            data,
            Reason.NEGATIVE_MARGIN,
            "CAC payback can't be calculated because gross margin is negative, "
            "so the cost of winning a customer is never earned back.",
        )
    if data.gross_margin_percent == 0:
        return _CAC_PAYBACK.cannot(
            data,
            Reason.ZERO_MARGIN,
            "CAC payback can't be calculated because gross margin is 0%, "
            "so the cost of winning a customer is never earned back.",
        )
    if data.revenue_per_customer_inr == 0:
        return _CAC_PAYBACK.cannot(
            data,
            Reason.NO_REVENUE,
            "CAC payback can't be calculated because each customer brings in ₹0 a month.",
        )
    monthly_margin = data.revenue_per_customer_inr * data.gross_margin_percent / _HUNDRED
    value = _round2(cac_exact / monthly_margin)
    return _CAC_PAYBACK.ok(
        data,
        value,
        f"CAC is paid back in {_plain(value)} months: CAC {inr(cac_exact)}, and each customer "
        f"adds {inr(monthly_margin)} a month after cost of goods.",
    )
