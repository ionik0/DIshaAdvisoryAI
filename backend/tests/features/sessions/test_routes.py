"""Session endpoints: limits, ownership, consent, paging."""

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
BID, CID = "b" * 32, "c" * 32
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(3),
    "capital_inr": None, "users_count": None, "paying_users": None, "created_at": WHEN,
}
CHAT_ROW = {
    "chat_id": CID, "business_id": BID, "messages_db": "sessions", "title": "New session",
    "created_at": WHEN, "last_active_at": WHEN,
}


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def sessions_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def app(alpha, sessions_db):
    app = create_app(Settings(_env_file=None, app_env="production", max_sessions_per_business=2))
    dbs = Databases({"alpha": alpha, "sessions": sessions_db})
    app.dependency_overrides[get_databases] = lambda: dbs
    return app


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app, headers=auth_header())


def test_start_without_a_body(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, {"n": Decimal(0)}])
    response = client.post(f"/api/businesses/{BID}/sessions")
    assert response.status_code == 201
    assert response.json()["title"] == "New session"
    assert alpha.calls[-1].params["messages_db"] == "sessions"


def test_start_with_a_title(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, {"n": Decimal(0)}])
    response = client.post(f"/api/businesses/{BID}/sessions", json={"title": "  Pricing  "})
    assert response.json()["title"] == "Pricing"


def test_limit_comes_from_settings(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, {"n": Decimal(2)}])
    response = client.post(f"/api/businesses/{BID}/sessions")
    assert (response.status_code, response.json()["code"]) == (409, "session_limit")


@pytest.mark.parametrize(
    "body", [{"title": ""}, {"title": "x" * 81}, {"title": "a\tb"}, {"business_id": "x"}]
)
def test_bad_title_is_422(client, alpha, body):
    alpha.answers.append(CONSENTED)
    assert client.post(f"/api/businesses/{BID}/sessions", json=body).status_code == 422


def test_list(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, [CHAT_ROW]])
    response = client.get(f"/api/businesses/{BID}/sessions?limit=5")
    assert [s["chat_id"] for s in response.json()] == [CID]
    assert alpha.calls[-1].params["limit"] == 5


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "limit=abc"])
def test_list_limit_is_checked(client, alpha, query):
    alpha.answers.append(CONSENTED)
    assert client.get(f"/api/businesses/{BID}/sessions?{query}").status_code == 422


def test_read(client, alpha, sessions_db):
    alpha.answers.extend([CONSENTED, CHAT_ROW])
    sessions_db.answers.append([
        {"message_id": "1" * 32, "seq": Decimal(1), "role": "founder", "content": "Hi",
         "created_at": WHEN},
    ])
    response = client.get(f"/api/sessions/{CID}?before_seq=5&limit=10")
    assert response.status_code == 200
    body = response.json()
    assert body["session"]["chat_id"] == CID
    assert body["messages"][0]["content"] == "Hi"
    assert sessions_db.calls[0].params["before_seq"] == 5


def test_someone_elses_session_is_404(client, alpha, sessions_db):
    alpha.answers.extend([CONSENTED, None])
    response = client.get(f"/api/sessions/{CID}")
    assert (response.status_code, response.json()["code"]) == (404, "not_found")
    assert sessions_db.calls == []  # the sessions DB is never touched


@pytest.mark.parametrize("query", ["before_seq=0", "limit=0", "limit=101"])
def test_read_paging_is_checked(client, alpha, query):
    alpha.answers.append(CONSENTED)
    assert client.get(f"/api/sessions/{CID}?{query}").status_code == 422


def test_malformed_ids_are_422(client, alpha):
    alpha.answers.extend([CONSENTED, CONSENTED])
    assert client.get("/api/sessions/not-a-session").status_code == 422
    assert client.post("/api/businesses/XYZ/sessions").status_code == 422


def test_consent_required(client, alpha):
    alpha.answers.append(None)
    assert client.get(f"/api/sessions/{CID}").status_code == 403


def test_sign_in_required(app, alpha):
    anonymous = TestClient(app)
    assert anonymous.post(f"/api/businesses/{BID}/sessions").status_code == 401
    assert anonymous.get(f"/api/businesses/{BID}/sessions").status_code == 401
    assert anonymous.get(f"/api/sessions/{CID}").status_code == 401
    assert alpha.calls == []
