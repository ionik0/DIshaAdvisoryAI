"""Billing endpoints: sign-in, consent, input checks, and the public webhook."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.payments import GOOD_SIGNATURE, FakePaymentGateway
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.core.ports import PaymentState
from app.features.billing.service import get_gateway
from app.features.consent.config import CONSENT_VERSION
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}
OID = "a" * 32
ROW = {
    "order_id": OID, "user_id": "user_test123", "plan": "starter", "tokens": 0,
    "amount_paise": 29900,
    "status": "created", "link_id": "plink_1", "link_url": "https://rzp.io/i/1",
    "paid_at": None, "plan_ends_at": None,
}
ORDERS, WEBHOOK = "/api/billing/orders", "/api/billing/webhook"
TOKENS, CANCEL = "/api/billing/tokens", "/api/billing/autopay/cancel"


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def gateway() -> FakePaymentGateway:
    return FakePaymentGateway()


@pytest.fixture
def client(alpha, gateway) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="development"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    app.dependency_overrides[get_gateway] = lambda: gateway
    return TestClient(app, headers=auth_header())


def test_buy_returns_the_payment_page(client, alpha):
    alpha.answers.extend([CONSENTED, None])  # consent, current plan
    response = client.post(ORDERS, json={"plan": "starter", "college_code": "RVCE"})
    assert response.status_code == 200
    assert set(response.json()) == {"order_id", "payment_url", "comes_back"}


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"plan": "gold"},
        {"plan": "starter", "price_inr": 1},  # the browser can't set a price
        {"plan": "starter", "amount_paise": 100},
        {"plan": "starter", "college_code": "rv ce'; --"},
        {"plan": "starter", "college_code": "X" * 21},
    ],
)
def test_bad_input_is_422(client, alpha, gateway, body):
    alpha.answers.extend([CONSENTED, None])
    assert client.post(ORDERS, json=body).status_code == 422
    assert gateway.created == []


def test_buy_tokens(client, alpha, gateway):
    alpha.answers.append(CONSENTED)
    response = client.post(TOKENS, json={"token": "starter_board", "quantity": 5})
    assert response.status_code == 200
    assert gateway.created[0]["amount_paise"] == 22050


@pytest.mark.parametrize(
    "body",
    [{}, {"token": "gold"}, {"token": "pro_board", "quantity": 2},
     {"token": "pro_board", "quantity": -1}, {"token": "pro_board", "price_inr": 1}],
)
def test_bad_token_input_is_422(client, alpha, gateway, body):
    alpha.answers.append(CONSENTED)
    assert client.post(TOKENS, json=body).status_code == 422
    assert gateway.created == []


def test_cancel_autopay(client, alpha, gateway):
    alpha.answers.extend([
        CONSENTED, [{"subscription_id": OID, "provider_id": "sub_1", "status": "active"}]
    ])
    assert client.post(CANCEL).status_code == 204
    assert gateway.cancelled == ["sub_1"]


def test_my_plan_on_free(client, alpha):
    alpha.answers.extend([CONSENTED, None])
    body = client.get("/api/billing/me").json()
    assert (body["plan"], body["ends_at"]) == ("free", None)
    assert (body["autopay"], body["tokens"]) == (False, [])
    assert body["on_sale"] == body["tokens_on_sale"] == []  # this app has no Razorpay keys


def test_check_my_order(client, alpha, gateway):
    gateway.state = PaymentState("plink_1", OID, 0, "INR", False, None)
    alpha.answers.extend([CONSENTED, ROW])
    response = client.post(f"{ORDERS}/{OID}/check")
    assert response.json() == {
        "order_id": OID, "plan": "starter", "tokens": 0, "autopay": False, "status": "pending",
        "payment_url": "https://rzp.io/i/1", "ends_at": None,
    }


def test_someone_elses_order_is_404_and_bad_ids_are_422(client, alpha):
    alpha.answers.extend([CONSENTED, None])
    assert client.post(f"{ORDERS}/{OID}/check").status_code == 404
    alpha.answers.append(CONSENTED)
    assert client.post(f"{ORDERS}/nope/check").status_code == 422


@pytest.mark.parametrize(
    ("method", "url"),
    [("GET", "/api/billing/me"), ("POST", ORDERS), ("POST", f"{ORDERS}/{OID}/check"),
     ("POST", TOKENS), ("POST", CANCEL)],
)
def test_sign_in_and_consent_required(client, alpha, gateway, method, url):
    body = {ORDERS: {"plan": "starter"}, TOKENS: {"token": "pro_board"}}.get(url)
    assert TestClient(client.app).request(method, url, json=body).status_code == 401
    alpha.answers.append(None)  # never accepted the terms
    assert client.request(method, url, json=body).status_code == 403
    assert gateway.created == []


def test_without_razorpay_keys_buying_is_503(alpha):
    app = create_app(Settings(_env_file=None, app_env="development"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    alpha.answers.extend([CONSENTED, None])
    response = TestClient(app, headers=auth_header()).post(ORDERS, json={"plan": "starter"})
    assert (response.status_code, response.json()["code"]) == (503, "payments_unavailable")


# --- the webhook (public, signed) -------------------------------------------------------------


def test_webhook_needs_no_sign_in_but_a_good_signature(client, alpha, gateway):
    gateway.state = PaymentState("plink_1", OID, 29900, "INR", True, "pay_1")
    razorpay = TestClient(client.app)  # no Clerk token

    for headers in ({}, {"X-Razorpay-Signature": "forged"}):
        response = razorpay.post(WEBHOOK, content=b"{}", headers=headers)
        assert (response.status_code, response.json()["code"]) == (400, "bad_webhook")
    assert alpha.calls == []

    alpha.answers.append(ROW)
    response = razorpay.post(
        WEBHOOK, content=b"{}", headers={"X-Razorpay-Signature": GOOD_SIGNATURE}
    )
    assert response.status_code == 200
    assert "SET status = 'paid'" in alpha.calls[-1].sql


def test_only_health_and_the_webhook_are_public():
    app = create_app(Settings(_env_file=None, app_env="production"))
    anonymous = TestClient(app)
    public = []
    for path, operations in app.openapi()["paths"].items():
        for method in operations:
            url = path.replace("{", "").replace("}", "")
            if anonymous.request(method.upper(), url, json={}).status_code != 401:
                public.append(path)
    assert public == ["/api/health"]  # the webhook is left out of the API listing on purpose
