"""Privacy endpoints: sign-in, consent, ownership, input checks."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.knowledge import FakeKnowledgeBase
from app.core.config import Settings
from app.core.db import Databases, get_databases
from app.features.consent.config import CONSENT_VERSION
from app.features.knowledge.service import get_knowledge
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN,
             "account_deleted_at": None}
BID = "b" * 32
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": None,
    "users_count": None, "paying_users": None, "created_at": WHEN,
}
BUSINESS_URL = f"/api/privacy/businesses/{BID}/delete"
ACCOUNT_URL = "/api/privacy/account/delete"


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def client(alpha) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    return TestClient(app, headers=auth_header())


def test_delete_business(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, 1])
    response = client.post(BUSINESS_URL, json={"confirm_name": "Kulhad Co."})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"deletes_on", "message"}
    assert not any(c.sql.startswith("DELETE") for c in alpha.calls)


def test_delete_business_hides_it_in_the_kb_when_set_up(client, alpha):
    kb = FakeKnowledgeBase()
    client.app.dependency_overrides[get_knowledge] = lambda: kb
    alpha.answers.extend([CONSENTED, BUSINESS_ROW, 1])
    response = client.post(BUSINESS_URL, json={"confirm_name": "Kulhad Co."})
    assert response.status_code == 200
    assert kb.privacy_calls == [("hide", BID)]


def test_wrong_name_is_422_and_nothing_changes(client, alpha):
    alpha.answers.extend([CONSENTED, BUSINESS_ROW])
    response = client.post(BUSINESS_URL, json={"confirm_name": "Other Co."})
    assert (response.status_code, response.json()["code"]) == (422, "confirm_mismatch")
    assert "Other Co." not in response.text  # the typed value is not echoed back
    assert not any(c.sql.startswith("UPDATE") for c in alpha.calls)


def test_someone_elses_business_is_404(client, alpha):
    alpha.answers.extend([CONSENTED, None])
    response = client.post(BUSINESS_URL, json={"confirm_name": "Kulhad Co."})
    assert response.status_code == 404
    assert not any(c.sql.startswith("UPDATE") for c in alpha.calls)


@pytest.mark.parametrize(
    "body", [{}, {"confirm_name": ""}, {"confirm_name": "x" * 81},
             {"confirm_name": "Kulhad Co.", "now": "2020-01-01"}]
)
def test_bad_business_input_is_422(client, alpha, body):
    alpha.answers.append(CONSENTED)
    assert client.post(BUSINESS_URL, json=body).status_code == 422


def test_malformed_business_id_is_422(client, alpha):
    alpha.answers.append(CONSENTED)
    response = client.post("/api/privacy/businesses/nope/delete", json={"confirm_name": "x"})
    assert response.status_code == 422


def test_deleting_a_business_needs_consent(client, alpha):
    alpha.answers.append(None)
    response = client.post(BUSINESS_URL, json={"confirm_name": "Kulhad Co."})
    assert (response.status_code, response.json()["code"]) == (403, "consent_required")


def test_delete_account(client, alpha):
    alpha.answers.append({"user_id": "user_test", "created_at": WHEN})  # get_me
    response = client.post(ACCOUNT_URL, json={"confirm": "DELETE"})
    assert response.status_code == 200
    updates = [c.sql.split()[1] for c in alpha.calls if c.sql.startswith("UPDATE")]
    assert updates == ["businesses", "users"]
    assert not any(c.sql.startswith("DELETE") for c in alpha.calls)


def test_deleting_the_account_does_not_need_consent(client, alpha):
    # No consent query at all: a founder who never accepted the terms can still leave.
    alpha.answers.append({"user_id": "user_test", "created_at": WHEN})
    assert client.post(ACCOUNT_URL, json={"confirm": "DELETE"}).status_code == 200
    assert not any("consent_records" in c.sql for c in alpha.calls)


@pytest.mark.parametrize("body", [{}, {"confirm": "delete"}, {"confirm": "yes"},
                                  {"confirm": "DELETE", "user_id": "user_other"}])
def test_bad_account_input_is_422(client, alpha, body):
    assert client.post(ACCOUNT_URL, json=body).status_code == 422
    assert alpha.calls == []


def test_sign_in_required(client):
    anonymous = TestClient(client.app)
    assert anonymous.post(ACCOUNT_URL, json={"confirm": "DELETE"}).status_code == 401
    assert anonymous.post(BUSINESS_URL, json={"confirm_name": "x"}).status_code == 401


def test_a_deleted_account_cant_use_the_app(client, alpha):
    alpha.answers.append({**CONSENTED, "account_deleted_at": WHEN})
    response = client.get("/api/businesses")
    assert (response.status_code, response.json()["code"]) == (403, "account_deleted")
