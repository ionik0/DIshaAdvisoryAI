"""/api/businesses/{business_id}/facts."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.features.consent.config import CONSENT_VERSION
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}
BID, FID = "b" * 32, "f" * 32
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": None, "users_count": None,
    "paying_users": None, "created_at": WHEN,
}
PENDING = {"fact_id": FID, "kind": "city", "value": "Pune", "status": "pending",
           "created_at": WHEN}
BASE = f"/api/businesses/{BID}/facts"


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def client(alpha) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    return TestClient(app, headers=auth_header())


def test_list(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, [PENDING]])
    body = client.get(BASE).json()
    assert body["pending"][0]["label"] == "City" and body["confirmed"] == []


def test_confirm_and_reject(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, PENDING, 0, 1])
    assert client.post(f"{BASE}/{FID}/confirm").json()["status"] == "confirmed"
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, PENDING, 1])
    assert client.post(f"{BASE}/{FID}/reject").json()["status"] == "rejected"


def test_set(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW])
    response = client.post(f"{BASE}/set/monthly_revenue_inr", json={"value": "₹1,50,000"})
    assert response.status_code == 200
    assert response.json()["value"] == "150000"


@pytest.mark.parametrize(
    ("url", "body"),
    [
        (f"{BASE}/set/valuation_inr", {"value": "1"}),  # not a fact we track
        (f"{BASE}/set/city", {"value": ""}),
        (f"{BASE}/set/city", {"value": "x" * 81}),
        (f"{BASE}/set/city", {"value": "Pune", "status": "confirmed"}),  # unknown field
        (f"{BASE}/nope/confirm", None),
    ],
)
def test_bad_input_is_422(client, alpha, url, body):
    alpha.answers.append(CONSENTED)
    assert client.post(url, json=body).status_code == 422


def test_someone_elses_business_is_404(client, alpha):
    alpha.answers.extend([CONSENTED, None])
    assert client.get(BASE).status_code == 404


def test_consent_and_sign_in_required(client, alpha):
    alpha.answers.append(None)
    assert client.get(BASE).status_code == 403
    assert TestClient(client.app).get(BASE).status_code == 401
