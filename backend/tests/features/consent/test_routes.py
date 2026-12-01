"""GET and POST /api/consent, and the require_consent gate later features use."""

from datetime import UTC, datetime
from typing import Annotated

import pytest
from fastapi import Depends
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.features.consent.config import CONSENT_VERSION
from app.features.consent.service import require_consent
from app.features.users.service import CurrentUser
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
GOOD = {
    "version": CONSENT_VERSION,
    "accept_storage": True,
    "accept_disclaimer": True,
    "anonymised_use": False,
}


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def app(alpha):
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})

    @app.get("/api/needs-consent")
    async def needs_consent(user: Annotated[CurrentUser, Depends(require_consent)]) -> dict:
        return {"user_id": user.user_id}

    return app


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app, headers=auth_header())


def test_get_consent(client):
    response = client.get("/api/consent")
    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] is False
    assert body["notice"]["version"] == CONSENT_VERSION
    assert body["notice"]["draft"] is True


def test_post_consent(client, alpha):
    alpha.answers.append({"user_id": "user_test123", "created_at": WHEN})
    response = client.post("/api/consent", json={**GOOD, "anonymised_use": True})
    assert response.status_code == 201
    assert response.json()["accepted"] is True
    assert alpha.calls[-1].params["user_id"] == "user_test123"


def test_outdated_text_is_409(client):
    response = client.post("/api/consent", json={**GOOD, "version": "2020-01-01"})
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "consent_outdated"
    assert body["request_id"] == response.headers["x-request-id"]


@pytest.mark.parametrize(
    "change",
    [
        {"accept_storage": False},
        {"accept_disclaimer": False},
        {"accept_storage": 1},  # must be exactly true, not something that looks true
        {"accept_storage": "true"},
        {"anonymised_use": "yes"},
        {"anonymised_use": 1},
        {"version": ""},
        {"version": "x" * 21},
        {"user_id": "user_victim"},  # unknown field: the user comes only from the token
    ],
)
def test_bad_input_is_422(client, alpha, change):
    response = client.post("/api/consent", json={**GOOD, **change})
    assert response.status_code == 422
    assert alpha.calls == []


@pytest.mark.parametrize("missing", ["accept_storage", "accept_disclaimer", "version"])
def test_required_items_are_required(client, missing):
    body = {k: v for k, v in GOOD.items() if k != missing}
    assert client.post("/api/consent", json=body).status_code == 422


def test_sign_in_required(app):
    anonymous = TestClient(app)
    assert anonymous.get("/api/consent").status_code == 401
    assert anonymous.post("/api/consent", json=GOOD).status_code == 401


# --- the gate -------------------------------------------------------------------------------


def test_gate_lets_a_founder_who_accepted_through(client, alpha):
    alpha.answers.append({"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN})
    response = client.get("/api/needs-consent")
    assert response.status_code == 200
    assert response.json() == {"user_id": "user_test123"}


@pytest.mark.parametrize(
    "latest", [None, {"version": "2020-01-01", "anonymised_use": False, "created_at": WHEN}]
)
def test_gate_stops_a_founder_without_current_consent(client, alpha, latest):
    alpha.answers.append(latest)
    response = client.get("/api/needs-consent")
    assert response.status_code == 403
    body = response.json()
    assert body["code"] == "consent_required"
    assert body["request_id"] == response.headers["x-request-id"]


def test_gate_needs_sign_in_first(app, alpha):
    assert TestClient(app).get("/api/needs-consent").status_code == 401
    assert alpha.calls == []
