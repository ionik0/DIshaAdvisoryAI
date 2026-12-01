"""/api/businesses: input limits, consent, ownership."""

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

WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}
GOOD = {"name": "Kulhad Co.", "industry": "food-beverage", "size": "micro", "team_size": 3,
        "stage": 2}
BID = "a" * 32


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def app(alpha):
    app = create_app(
        Settings(_env_file=None, app_env="production", max_businesses_per_user=3)
    )
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    return app


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app, headers=auth_header())


def test_form_options(client):
    body = client.get("/api/businesses/form-options").json()
    assert {"value": "edtech", "label": "Education / Edtech"} in body["industries"]
    assert body["sizes"][0] == {"value": "solo", "label": "Solo founder"}


def test_create(client, alpha):
    alpha.answers.extend([CONSENTED, {"n": Decimal(0)}])
    response = client.post("/api/businesses", json={**GOOD, "capital_inr": 50_000_000})
    assert response.status_code == 201
    body = response.json()
    assert body["business"]["stage_name"] == "MVP / Validation"
    assert body["warnings"][0]["field"] == "capital_inr"
    assert alpha.calls[-1].params["user_id"] == "user_test123"


def test_limit_comes_from_settings(client, alpha):
    alpha.answers.extend([CONSENTED, {"n": Decimal(3)}])
    response = client.post("/api/businesses", json=GOOD)
    assert response.status_code == 409
    assert response.json()["code"] == "business_limit"


def test_list_uses_the_limit_as_page_size(client, alpha):
    alpha.answers.extend([CONSENTED, []])
    assert client.get("/api/businesses").json() == []
    assert alpha.calls[-1].params == {"user_id": "user_test123", "limit": 3}


def test_get_someone_elses_business_is_404(client, alpha):
    alpha.answers.extend([CONSENTED, None])
    response = client.get(f"/api/businesses/{BID}")
    assert response.status_code == 404
    assert response.json()["code"] == "not_found"


@pytest.mark.parametrize("bad_id", ["123", "A" * 32, "g" * 32, "a" * 33])
def test_malformed_id_never_reaches_the_business_query(client, alpha, bad_id):
    # FastAPI runs the consent check first, then rejects the ID before the route runs.
    alpha.answers.append(CONSENTED)
    response = client.get(f"/api/businesses/{bad_id}")
    assert response.status_code == 422
    assert len(alpha.calls) == 1 and "FROM consent_records" in alpha.calls[0].sql


def test_path_tricks_do_not_match_the_route(client, alpha):
    response = client.get("/api/businesses/../users/me")
    assert response.status_code != 200 or "business_id" not in response.text


@pytest.mark.parametrize(
    "change",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 81},
        {"name": "Bad\nname"},
        {"industry": "crypto-casino"},
        {"size": "huge"},
        {"team_size": 0},
        {"team_size": 1_000_001},
        {"stage": 5},
        {"stage": 0},
        {"capital_inr": -1},
        {"capital_inr": 10**16},
        {"users": -5},
        {"user_id": "user_victim"},
        {"stage_db": "stage4"},
    ],
)
def test_bad_input_is_422(client, alpha, change):
    alpha.answers.append(CONSENTED)
    response = client.post("/api/businesses", json={**GOOD, **change})
    assert response.status_code == 422
    assert all(call.method != "execute" for call in alpha.calls)


def test_name_is_trimmed(client, alpha):
    alpha.answers.extend([CONSENTED, {"n": Decimal(0)}])
    response = client.post("/api/businesses", json={**GOOD, "name": "  Kulhad Co.  "})
    assert response.json()["business"]["name"] == "Kulhad Co."


def test_consent_required(client, alpha):
    alpha.answers.append(None)  # no consent yet
    response = client.post("/api/businesses", json=GOOD)
    assert response.status_code == 403
    assert response.json()["code"] == "consent_required"


def test_sign_in_required(app, alpha):
    anonymous = TestClient(app)
    assert anonymous.get("/api/businesses").status_code == 401
    assert anonymous.post("/api/businesses", json=GOOD).status_code == 401
    assert anonymous.get("/api/businesses/form-options").status_code == 401
    assert alpha.calls == []
