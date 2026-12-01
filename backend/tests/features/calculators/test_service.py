from decimal import Decimal as D

import pytest

from app.features.calculators import service as calc
from app.features.calculators.service import (
    BreakEvenInput,
    BurnInput,
    CacInput,
    CacPaybackInput,
    GrossMarginInput,
    LtvCacInput,
    LtvInput,
    Reason,
    RunwayInput,
    Status,
    UnitPriceInput,
)


def _ok(result, value: str):
    assert result.status is Status.OK
    assert result.reason is None
    assert str(result.value) == value


def _cannot(result, reason: Reason):
    assert result.status is Status.CANNOT_COMPUTE
    assert result.value is None
    assert result.reason is reason


# --- fix: money rounds the normal way (half up) ---------------------------------------------


def test_money_rounds_half_up():
    # 4.69 / 2 = 2.345 -> 2.35 (Python's default rounding would give 2.34)
    _ok(calc.cac(CacInput(sales_marketing_spend_inr=D("4.69"), new_customers=2)), "2.35")


def test_results_have_two_decimals():
    _ok(calc.cac(CacInput(sales_marketing_spend_inr=100000, new_customers=3)), "33333.33")


def test_negative_half_rounds_away_from_zero():
    # (200 - 200.01) / 200 * 100 = -0.005 -> -0.01, the same as Java's RoundingMode.HALF_UP
    result = calc.gross_margin(GrossMarginInput(revenue_inr=200, cost_of_goods_inr=D("200.01")))
    _ok(result, "-0.01")


def test_never_negative_zero():
    # -0.001% rounds to 0, shown as "0.00", never "-0.00"
    data = GrossMarginInput(revenue_inr=1000, cost_of_goods_inr=D("1000.01"))
    result = calc.gross_margin(data)
    _ok(result, "0.00")
    assert result.message == "Gross margin is 0%."


def test_large_amounts_stay_exact():
    # ₹1 lakh crore spread over 3 new customers
    result = calc.cac(CacInput(sales_marketing_spend_inr=10**12, new_customers=3))
    _ok(result, "333333333333.33")
    assert result.message == "CAC is ₹3,33,33,33,33,333.33 per new customer."


# --- gross margin ---------------------------------------------------------------------------


def test_gross_margin():
    result = calc.gross_margin(GrossMarginInput(revenue_inr=100000, cost_of_goods_inr=60000))
    _ok(result, "40.00")
    assert result.message == "Gross margin is 40%."
    assert result.inputs == {"revenue_inr": D(100000), "cost_of_goods_inr": D(60000)}


def test_gross_margin_negative_is_shown():
    result = calc.gross_margin(GrossMarginInput(revenue_inr=100000, cost_of_goods_inr=120000))
    _ok(result, "-20.00")
    assert result.message == (
        "Gross margin is -20%. Cost of goods is more than revenue, so sales lose money."
    )


def test_gross_margin_rounds():
    _ok(calc.gross_margin(GrossMarginInput(revenue_inr=3, cost_of_goods_inr=1)), "66.67")


def test_gross_margin_no_revenue():
    result = calc.gross_margin(GrossMarginInput(revenue_inr=0, cost_of_goods_inr=500))
    _cannot(result, Reason.NO_REVENUE)


# --- contribution per unit ------------------------------------------------------------------


def test_contribution_per_unit():
    data = UnitPriceInput(price_per_unit_inr=500, variable_cost_per_unit_inr=350)
    result = calc.contribution_per_unit(data)
    _ok(result, "150.00")
    assert result.message == "Each unit adds ₹150 towards fixed costs."


def test_contribution_negative_is_shown():
    data = UnitPriceInput(price_per_unit_inr=300, variable_cost_per_unit_inr=350)
    result = calc.contribution_per_unit(data)
    _ok(result, "-50.00")
    assert result.message == "Each unit loses ₹50: variable cost is more than the price."


# --- burn rate and runway -------------------------------------------------------------------


def test_burn_rate():
    result = calc.burn_rate(BurnInput(monthly_expenses_inr=250000, monthly_revenue_inr=50000))
    _ok(result, "200000.00")
    assert result.message == "Burn rate is ₹2,00,000 a month."


def test_burn_rate_not_burning():
    result = calc.burn_rate(BurnInput(monthly_expenses_inr=50000, monthly_revenue_inr=100000))
    _ok(result, "0.00")
    assert result.message == "Not burning cash: revenue is ₹50,000 a month more than expenses."


def test_burn_rate_revenue_equals_expenses():
    result = calc.burn_rate(BurnInput(monthly_expenses_inr=50000, monthly_revenue_inr=50000))
    _ok(result, "0.00")
    assert result.message == "Not burning cash: revenue equals expenses."


def test_runway():
    data = RunwayInput(cash_inr=1500000, monthly_expenses_inr=250000, monthly_revenue_inr=50000)
    result = calc.runway(data)
    _ok(result, "7.50")
    assert result.message == (
        "Runway is 7.5 months: ₹15,00,000 cash at a burn of ₹2,00,000 a month."
    )


def test_runway_not_burning():
    data = RunwayInput(cash_inr=100, monthly_expenses_inr=10, monthly_revenue_inr=10)
    _cannot(calc.runway(data), Reason.NOT_BURNING)


def test_runway_no_cash_left():
    data = RunwayInput(cash_inr=0, monthly_expenses_inr=10, monthly_revenue_inr=0)
    _ok(calc.runway(data), "0.00")


# --- fix: break-even units always round up --------------------------------------------------


def _break_even(fixed=6200, price=500, variable=350):
    return BreakEvenInput(
        monthly_fixed_costs_inr=fixed, price_per_unit_inr=price, variable_cost_per_unit_inr=variable
    )


def test_break_even_units_round_up():
    result = calc.break_even_units(_break_even())  # 6200 / 150 = 41.33
    _ok(result, "42")
    assert result.message == "Break-even is 42 units a month."


def test_break_even_units_exact_stays():
    _ok(calc.break_even_units(_break_even(fixed=6000)), "40")


def test_break_even_units_is_a_plain_whole_number():
    # 6000 / 150.0 is Decimal("4E+1") inside Python; the result must still read "40".
    data = _break_even(fixed=6000, price=D("500.5"), variable=D("350.5"))
    _ok(calc.break_even_units(data), "40")


def test_break_even_revenue_uses_rounded_up_units():
    result = calc.break_even_revenue(_break_even())
    _ok(result, "21000.00")  # 42 units * 500
    assert result.message == "Break-even revenue is ₹21,000 a month (42 units at ₹500)."


@pytest.mark.parametrize(
    ("price", "reason"), [(300, Reason.NEGATIVE_MARGIN), (350, Reason.ZERO_MARGIN)]
)
def test_break_even_cannot(price, reason):
    _cannot(calc.break_even_units(_break_even(price=price)), reason)
    _cannot(calc.break_even_revenue(_break_even(price=price)), reason)


# --- CAC ------------------------------------------------------------------------------------


def test_cac():
    result = calc.cac(CacInput(sales_marketing_spend_inr=90000, new_customers=30))
    _ok(result, "3000.00")
    assert result.message == "CAC is ₹3,000 per new customer."


def test_cac_no_new_customers():
    result = calc.cac(CacInput(sales_marketing_spend_inr=90000, new_customers=0))
    _cannot(result, Reason.NO_NEW_CUSTOMERS)


# --- LTV, with fixes: churn 0 asks the founder, percentages mean percent ---------------------


def _ltv(margin=40, churn=4, revenue=1000):
    return LtvInput(
        revenue_per_customer_inr=revenue, gross_margin_percent=margin, monthly_churn_percent=churn
    )


def test_ltv():
    result = calc.ltv(_ltv())  # 1000 * 40% / 4%
    _ok(result, "10000.00")
    assert result.message == "LTV is ₹10,000 per customer."


def test_ltv_zero_churn_asks_the_founder():
    result = calc.ltv(_ltv(churn=0))
    _cannot(result, Reason.ZERO_CHURN)
    assert "Ask the founder for an expected monthly churn." in result.message


def test_ltv_negative_margin_cannot_compute():
    _cannot(calc.ltv(_ltv(margin=-10)), Reason.NEGATIVE_MARGIN)


def test_ltv_zero_margin_is_zero():
    _ok(calc.ltv(_ltv(margin=0)), "0.00")


def test_percent_means_percent():
    # 40 means 40%. 0.4 means 0.4%, so LTV is 100 times smaller, not the same.
    _ok(calc.ltv(_ltv(margin=D("0.4"))), "100.00")


# --- LTV:CAC --------------------------------------------------------------------------------


def _ltv_cac(**overrides):
    values = {
        "revenue_per_customer_inr": 1000,
        "gross_margin_percent": 40,
        "monthly_churn_percent": 4,
        "sales_marketing_spend_inr": 90000,
        "new_customers": 30,
    }
    values.update(overrides)
    return calc.ltv_to_cac(LtvCacInput(**values))


def test_ltv_to_cac():
    result = _ltv_cac()
    _ok(result, "3.33")
    assert result.message == "LTV:CAC is 3.33 (LTV ₹10,000, CAC ₹3,000)."


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"monthly_churn_percent": 0}, Reason.ZERO_CHURN),
        ({"gross_margin_percent": -5}, Reason.NEGATIVE_MARGIN),
        ({"new_customers": 0}, Reason.NO_NEW_CUSTOMERS),
        ({"sales_marketing_spend_inr": 0}, Reason.ZERO_CAC),
    ],
)
def test_ltv_to_cac_cannot(overrides, reason):
    _cannot(_ltv_cac(**overrides), reason)


def test_ltv_to_cac_uses_exact_values():
    # CAC is exactly 0.125 (shown as ₹0.13). The ratio uses 0.125: 1 / 0.125 = 8, not 7.69.
    result = _ltv_cac(
        revenue_per_customer_inr=1,
        gross_margin_percent=100,
        monthly_churn_percent=100,
        sales_marketing_spend_inr=D("0.25"),
        new_customers=2,
    )
    _ok(result, "8.00")


# --- CAC payback ----------------------------------------------------------------------------


def _payback(**overrides):
    values = {
        "sales_marketing_spend_inr": 90000,
        "new_customers": 30,
        "revenue_per_customer_inr": 1000,
        "gross_margin_percent": 40,
    }
    values.update(overrides)
    return calc.cac_payback(CacPaybackInput(**values))


def test_cac_payback():
    result = _payback()  # 3000 / (1000 * 40%)
    _ok(result, "7.50")
    assert result.message == (
        "CAC is paid back in 7.5 months: CAC ₹3,000, and each customer adds ₹400 a month "
        "after cost of goods."
    )


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"gross_margin_percent": -5}, Reason.NEGATIVE_MARGIN),
        ({"gross_margin_percent": 0}, Reason.ZERO_MARGIN),
        ({"revenue_per_customer_inr": 0}, Reason.NO_REVENUE),
        ({"new_customers": 0}, Reason.NO_NEW_CUSTOMERS),
    ],
)
def test_cac_payback_cannot(overrides, reason):
    _cannot(_payback(**overrides), reason)


def test_cac_payback_free_customers():
    _ok(_payback(sales_marketing_spend_inr=0), "0.00")
