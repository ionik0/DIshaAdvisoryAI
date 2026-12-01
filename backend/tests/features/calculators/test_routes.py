import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.clerk_test_keys import auth_header

client = TestClient(create_app(), headers=auth_header())
_UNIT = {"price_per_unit_inr": 500, "variable_cost_per_unit_inr": 350}
_BREAK_EVEN = {**_UNIT, "monthly_fixed_costs_inr": 6200}
_BURN = {"monthly_expenses_inr": 250000, "monthly_revenue_inr": 50000}
_LTV = {"revenue_per_customer_inr": 1000, "gross_margin_percent": 40, "monthly_churn_percent": 4}
_CAC = {"sales_marketing_spend_inr": 90000, "new_customers": 30}
_PAYBACK = {**_CAC, "revenue_per_customer_inr": 1000, "gross_margin_percent": 40}


def test_sign_in_required():
    response = TestClient(create_app()).post("/api/calculators/cac", json=_CAC)
    assert response.status_code == 401


@pytest.mark.parametrize(
    ("path", "body", "value"),
    [
        ("gross-margin", {"revenue_inr": 100000, "cost_of_goods_inr": 60000}, "40.00"),
        ("contribution-per-unit", _UNIT, "150.00"),
        ("burn-rate", _BURN, "200000.00"),
        ("runway", {**_BURN, "cash_inr": 1500000}, "7.50"),
        ("break-even-units", _BREAK_EVEN, "42"),
        ("break-even-revenue", _BREAK_EVEN, "21000.00"),
        ("cac", _CAC, "3000.00"),
        ("ltv", _LTV, "10000.00"),
        ("ltv-to-cac", {**_LTV, **_CAC}, "3.33"),
        ("cac-payback", _PAYBACK, "7.50"),
    ],
)
def test_each_calculator(path, body, value):
    response = client.post(f"/api/calculators/{path}", json=body)
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "ok"
    assert result["value"] == value  # a string, so no precision is lost
    assert result["message"]


def test_cannot_compute_is_a_normal_answer():
    response = client.post("/api/calculators/ltv", json={**_LTV, "monthly_churn_percent": 0})
    assert response.status_code == 200
    result = response.json()
    assert result["status"] == "cannot_compute"
    assert result["reason"] == "zero_churn"
    assert result["value"] is None


def test_negative_margin_is_accepted_as_input():
    response = client.post("/api/calculators/ltv", json={**_LTV, "gross_margin_percent": -10})
    assert response.status_code == 200
    assert response.json()["reason"] == "negative_margin"


def test_json_numbers_round_half_up():
    # 5.35 / 2 = 2.675 -> 2.68. Would be 2.67 if the JSON number were read as a binary float.
    body = {"sales_marketing_spend_inr": 5.35, "new_customers": 2}
    assert client.post("/api/calculators/cac", json=body).json()["value"] == "2.68"


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("cac", {"sales_marketing_spend_inr": -1, "new_customers": 2}),
        ("cac", {"sales_marketing_spend_inr": 100}),
        ("cac", {"sales_marketing_spend_inr": 100, "new_customers": 1.5}),
        ("cac", {"sales_marketing_spend_inr": "NaN", "new_customers": 2}),
        ("cac", {"sales_marketing_spend_inr": "Infinity", "new_customers": 2}),
        ("cac", {"sales_marketing_spend_inr": "1,00,000", "new_customers": 2}),
        ("cac", {"sales_marketing_spend_inr": 1e40, "new_customers": 3}),  # used to crash (500)
        ("cac", {"sales_marketing_spend_inr": "10000000000000", "new_customers": 2}),  # 14 digits
        ("cac", {"sales_marketing_spend_inr": "4.695", "new_customers": 2}),  # 3 decimals
        ("cac", {"sales_marketing_spend_inr": 100, "new_customers": 1_000_000_001}),
        ("cac", {**_CAC, "discount": 5}),  # unknown field
        ("ltv", {**_LTV, "gross_margin_percent": 101}),
        ("ltv", {**_LTV, "gross_margin_percent": -10001}),
        ("ltv", {**_LTV, "monthly_churn_percent": 101}),
        ("ltv", {**_LTV, "monthly_churn_percent": -1}),
        ("ltv", {**_LTV, "monthly_churn_percent": "4.555"}),
    ],
)
def test_bad_input_is_422(path, body):
    assert client.post(f"/api/calculators/{path}", json=body).status_code == 422


_MAX = "9999999999999.99"  # largest allowed amount
_MAX_UNIT = {"price_per_unit_inr": _MAX, "variable_cost_per_unit_inr": "9999999999999.98"}


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("gross-margin", {"revenue_inr": "0.01", "cost_of_goods_inr": _MAX}),
        ("runway", {"cash_inr": _MAX, "monthly_expenses_inr": "0.01", "monthly_revenue_inr": 0}),
        ("break-even-units", {**_MAX_UNIT, "monthly_fixed_costs_inr": _MAX}),
        ("break-even-revenue", {**_MAX_UNIT, "monthly_fixed_costs_inr": _MAX}),
        ("cac", {"sales_marketing_spend_inr": "0.01", "new_customers": 1_000_000_000}),
        ("ltv", {**_LTV, "revenue_per_customer_inr": _MAX, "monthly_churn_percent": "0.01"}),
        (
            "ltv-to-cac",
            {
                **_LTV,
                "revenue_per_customer_inr": _MAX,
                "gross_margin_percent": 100,
                "monthly_churn_percent": "0.01",
                "sales_marketing_spend_inr": "0.01",
                "new_customers": 1_000_000_000,
            },
        ),
        (
            "cac-payback",
            {
                "sales_marketing_spend_inr": _MAX,
                "new_customers": 1,
                "revenue_per_customer_inr": "0.01",
                "gross_margin_percent": "0.01",
            },
        ),
    ],
)
def test_extreme_inputs_never_crash(path, body):
    # The largest and smallest allowed numbers give an answer, never a 500.
    response = client.post(f"/api/calculators/{path}", json=body)
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
