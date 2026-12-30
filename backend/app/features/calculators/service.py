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

from decimal import ROUND_CEILING, ROUND_HALF_UP, Context, Decimal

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
    "CALCULATOR_INPUTS",
    "CALCULATOR_NAMES",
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
    "UnknownCalculatorError",
    "break_even_revenue",
    "break_even_units",
    "burn_rate",
    "cac",
    "cac_payback",
    "contribution_per_unit",
    "gross_margin",
    "ltv",
    "ltv_to_cac",
    "run_by_name",
    "runway",
]

_HUNDRED = Decimal(100)
_ZERO = Decimal("0.00")
_CENT = Decimal("0.01")
_WHOLE = Decimal(1)
# Rounding works on up to 50 digits, so even the largest allowed inputs never overflow.
_WIDE = Context(prec=50)


# --- helpers --------------------------------------------------------------------------------


class _CannotCompute(Exception):
    """Raised by a shared step when the result would be meaningless (like a Java checked
    exception: every caller catches it and returns a "can't be calculated" result)."""

    def __init__(self, reason: Reason, message: str) -> None:
        super().__init__(message)
        self.reason = reason
        self.message = message


class _Calc:
    """One calculator call: its name, unit, formula and inputs. Builds the result."""

    def __init__(self, name: str, unit: Unit, formula: str, data: BaseModel) -> None:
        self.name = name
        self.unit = unit
        self.formula = formula
        self.data = data

    def ok(self, value: Decimal, message: str) -> CalcResult:
        return self._result(Status.OK, value, None, message)

    def cannot(self, reason: Reason, message: str) -> CalcResult:
        return self._result(Status.CANNOT_COMPUTE, None, reason, message)

    def _result(
        self, status: Status, value: Decimal | None, reason: Reason | None, message: str
    ) -> CalcResult:
        return CalcResult(
            name=self.name,
            status=status,
            value=value,
            unit=self.unit,
            formula=self.formula,
            inputs=self.data.model_dump(),
            reason=reason,
            message=message,
        )


def _round2(value: Decimal) -> Decimal:
    """Round half up to 2 decimals: 2.345 -> 2.35 (Python's default would give 2.34).
    Never returns "-0.00"."""
    rounded = value.quantize(_CENT, rounding=ROUND_HALF_UP, context=_WIDE)
    return _ZERO if rounded == 0 else rounded


def _round_up(value: Decimal) -> Decimal:
    """Round up to a whole number: 41.3 -> 42."""
    return value.quantize(_WHOLE, rounding=ROUND_CEILING, context=_WIDE)


def _plain(value: Decimal) -> str:
    """Number for messages, without trailing zeros: 7.50 -> 7.5, 40.00 -> 40."""
    text = f"{_round2(value):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


# --- shared steps: exact values, not rounded ------------------------------------------------


def _break_even_units(fixed_costs: Decimal, price: Decimal, variable_cost: Decimal) -> Decimal:
    per_unit = price - variable_cost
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
    return _round_up(fixed_costs / per_unit)


def _cac(spend: Decimal, new_customers: int) -> Decimal:
    if new_customers == 0:
        raise _CannotCompute(
            Reason.NO_NEW_CUSTOMERS,
            "CAC can't be calculated because there were 0 new customers this month.",
        )
    return spend / new_customers


def _ltv(revenue_per_customer: Decimal, margin_percent: Decimal, churn_percent: Decimal) -> Decimal:
    if margin_percent < 0:
        raise _CannotCompute(
            Reason.NEGATIVE_MARGIN,
            "LTV can't be calculated because gross margin is negative: "
            "each customer costs more than they bring in.",
        )
    if churn_percent == 0:
        raise _CannotCompute(
            Reason.ZERO_CHURN,
            "LTV can't be calculated with 0% churn, because no customer would ever leave. "
            "Ask the founder for an expected monthly churn.",
        )
    return revenue_per_customer * margin_percent / churn_percent


# --- calculators ----------------------------------------------------------------------------


def gross_margin(data: GrossMarginInput) -> CalcResult:
    """Share of revenue left after the direct cost of what was sold. Can be negative."""
    calc = _Calc(
        "gross_margin",
        Unit.PERCENT,
        "(revenue_inr - cost_of_goods_inr) / revenue_inr * 100",
        data,
    )
    if data.revenue_inr == 0:
        return calc.cannot(
            Reason.NO_REVENUE, "Gross margin can't be calculated because revenue is ₹0."
        )
    value = _round2((data.revenue_inr - data.cost_of_goods_inr) / data.revenue_inr * _HUNDRED)
    message = f"Gross margin is {_plain(value)}%."
    if value < 0:
        message += " Cost of goods is more than revenue, so sales lose money."
    return calc.ok(value, message)


def contribution_per_unit(data: UnitPriceInput) -> CalcResult:
    """What one unit adds towards fixed costs. Negative when it costs more than its price."""
    calc = _Calc(
        "contribution_per_unit",
        Unit.INR,
        "price_per_unit_inr - variable_cost_per_unit_inr",
        data,
    )
    value = _round2(data.price_per_unit_inr - data.variable_cost_per_unit_inr)
    if value < 0:
        return calc.ok(
            value, f"Each unit loses {inr(-value)}: variable cost is more than the price."
        )
    return calc.ok(value, f"Each unit adds {inr(value)} towards fixed costs.")


def burn_rate(data: BurnInput) -> CalcResult:
    """Cash lost per month. 0 when revenue covers expenses."""
    calc = _Calc(
        "burn_rate",
        Unit.INR,
        "monthly_expenses_inr - monthly_revenue_inr, or 0 if that is negative",
        data,
    )
    burn = data.monthly_expenses_inr - data.monthly_revenue_inr
    if burn > 0:
        value = _round2(burn)
        return calc.ok(value, f"Burn rate is {inr(value)} a month.")
    if burn < 0:
        return calc.ok(
            _ZERO, f"Not burning cash: revenue is {inr(-burn)} a month more than expenses."
        )
    return calc.ok(_ZERO, "Not burning cash: revenue equals expenses.")


def runway(data: RunwayInput) -> CalcResult:
    """Months until cash runs out at the current burn rate."""
    calc = _Calc(
        "runway",
        Unit.MONTHS,
        "cash_inr / (monthly_expenses_inr - monthly_revenue_inr)",
        data,
    )
    burn = data.monthly_expenses_inr - data.monthly_revenue_inr
    if burn <= 0:
        return calc.cannot(
            Reason.NOT_BURNING,
            "Runway has no limit at these numbers: revenue covers expenses, "
            "so cash is not going down.",
        )
    value = _round2(data.cash_inr / burn)
    return calc.ok(
        value,
        f"Runway is {_plain(value)} months: {inr(data.cash_inr)} cash "
        f"at a burn of {inr(burn)} a month.",
    )


def break_even_units(data: BreakEvenInput) -> CalcResult:
    """Units to sell each month to cover fixed costs. Always rounded up to a whole unit."""
    calc = _Calc(
        "break_even_units",
        Unit.UNITS,
        "monthly_fixed_costs_inr / (price_per_unit_inr - variable_cost_per_unit_inr), rounded up",
        data,
    )
    try:
        units = _break_even_units(
            data.monthly_fixed_costs_inr, data.price_per_unit_inr, data.variable_cost_per_unit_inr
        )
    except _CannotCompute as problem:
        return calc.cannot(problem.reason, problem.message)
    return calc.ok(units, f"Break-even is {group_indian(int(units))} units a month.")


def break_even_revenue(data: BreakEvenInput) -> CalcResult:
    """Revenue per month at break-even: break-even units (rounded up) times the price."""
    calc = _Calc("break_even_revenue", Unit.INR, "break-even units * price_per_unit_inr", data)
    try:
        units = _break_even_units(
            data.monthly_fixed_costs_inr, data.price_per_unit_inr, data.variable_cost_per_unit_inr
        )
    except _CannotCompute as problem:
        return calc.cannot(problem.reason, problem.message)
    value = _round2(units * data.price_per_unit_inr)
    return calc.ok(
        value,
        f"Break-even revenue is {inr(value)} a month "
        f"({group_indian(int(units))} units at {inr(data.price_per_unit_inr)}).",
    )


def cac(data: CacInput) -> CalcResult:
    """Customer acquisition cost: what it cost to win one new customer this month."""
    calc = _Calc("cac", Unit.INR, "sales_marketing_spend_inr / new_customers", data)
    try:
        exact = _cac(data.sales_marketing_spend_inr, data.new_customers)
    except _CannotCompute as problem:
        return calc.cannot(problem.reason, problem.message)
    value = _round2(exact)
    return calc.ok(value, f"CAC is {inr(value)} per new customer.")


def ltv(data: LtvInput) -> CalcResult:
    """Lifetime value: the gross margin one customer brings in before they leave."""
    calc = _Calc(
        "ltv",
        Unit.INR,
        "revenue_per_customer_inr * gross_margin_percent / monthly_churn_percent",
        data,
    )
    try:
        exact = _ltv(
            data.revenue_per_customer_inr, data.gross_margin_percent, data.monthly_churn_percent
        )
    except _CannotCompute as problem:
        return calc.cannot(problem.reason, problem.message)
    value = _round2(exact)
    return calc.ok(value, f"LTV is {inr(value)} per customer.")


def ltv_to_cac(data: LtvCacInput) -> CalcResult:
    """LTV divided by CAC, both worked out here from the raw inputs."""
    calc = _Calc("ltv_to_cac", Unit.RATIO, "LTV / CAC", data)
    try:
        ltv_exact = _ltv(
            data.revenue_per_customer_inr, data.gross_margin_percent, data.monthly_churn_percent
        )
        cac_exact = _cac(data.sales_marketing_spend_inr, data.new_customers)
    except _CannotCompute as problem:
        return calc.cannot(problem.reason, problem.message)
    if cac_exact == 0:
        return calc.cannot(
            Reason.ZERO_CAC,
            "LTV:CAC can't be calculated because CAC is ₹0 (no sales and marketing spend).",
        )
    value = _round2(ltv_exact / cac_exact)
    return calc.ok(
        value, f"LTV:CAC is {_plain(value)} (LTV {inr(ltv_exact)}, CAC {inr(cac_exact)})."
    )


def cac_payback(data: CacPaybackInput) -> CalcResult:
    """Months of gross margin from one customer needed to earn back their CAC."""
    calc = _Calc(
        "cac_payback",
        Unit.MONTHS,
        "CAC / (revenue_per_customer_inr * gross_margin_percent / 100)",
        data,
    )
    try:
        cac_exact = _cac(data.sales_marketing_spend_inr, data.new_customers)
    except _CannotCompute as problem:
        return calc.cannot(problem.reason, problem.message)
    if data.gross_margin_percent < 0:
        return calc.cannot(
            Reason.NEGATIVE_MARGIN,
            "CAC payback can't be calculated because gross margin is negative, "
            "so the cost of winning a customer is never earned back.",
        )
    if data.gross_margin_percent == 0:
        return calc.cannot(
            Reason.ZERO_MARGIN,
            "CAC payback can't be calculated because gross margin is 0%, "
            "so the cost of winning a customer is never earned back.",
        )
    if data.revenue_per_customer_inr == 0:
        return calc.cannot(
            Reason.NO_REVENUE,
            "CAC payback can't be calculated because each customer brings in ₹0 a month.",
        )
    monthly_margin = data.revenue_per_customer_inr * data.gross_margin_percent / _HUNDRED
    value = _round2(cac_exact / monthly_margin)
    return calc.ok(
        value,
        f"CAC is paid back in {_plain(value)} months: CAC {inr(cac_exact)}, and each customer "
        f"adds {inr(monthly_margin)} a month after cost of goods.",
    )


# --- by name, for the agents ------------------------------------------------------------------
# A model asks for a calculation by name. Only these names exist (an allow-list, rule 30), and the
# inputs go through the same input model as the HTTP endpoint, so the same limits apply.

_BY_NAME = {
    "gross_margin": (GrossMarginInput, gross_margin),
    "contribution_per_unit": (UnitPriceInput, contribution_per_unit),
    "burn_rate": (BurnInput, burn_rate),
    "runway": (RunwayInput, runway),
    "break_even_units": (BreakEvenInput, break_even_units),
    "break_even_revenue": (BreakEvenInput, break_even_revenue),
    "cac": (CacInput, cac),
    "ltv": (LtvInput, ltv),
    "ltv_to_cac": (LtvCacInput, ltv_to_cac),
    "cac_payback": (CacPaybackInput, cac_payback),
}
CALCULATOR_NAMES: tuple[str, ...] = tuple(_BY_NAME)
# Each calculator's exact input names, for the agents' prompt: the input models refuse any
# other name, so a model that has to guess the names gets every calculation refused.
CALCULATOR_INPUTS: dict[str, tuple[str, ...]] = {
    name: tuple(input_model.model_fields) for name, (input_model, _) in _BY_NAME.items()
}


class UnknownCalculatorError(ValueError):
    """No calculator has this name."""


def run_by_name(name: str, inputs: dict[str, object]) -> CalcResult:
    """Run one calculator by name. Raises UnknownCalculatorError, or pydantic's ValidationError
    when the inputs break the calculator's limits."""
    entry = _BY_NAME.get(name)  # one lookup
    if entry is None:
        raise UnknownCalculatorError(f"Unknown calculator: {name!r}")
    input_model, calculate = entry
    return calculate(input_model.model_validate(inputs))
