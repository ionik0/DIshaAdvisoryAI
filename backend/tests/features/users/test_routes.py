"""GET /api/users/me, and the sign-in check every protected endpoint uses."""

import logging
import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import Databases, DatabaseUnavailableError, get_databases
from app.main import create_app
from tests.clerk_test_keys import auth_header, make_token

CREATED = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def client(alpha) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    return TestClient(app)


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


# --- signed in ------------------------------------------------------------------------------


def test_me(client, alpha):
    alpha.answers.append({"user_id": "user_test123", "created_at": CREATED})
    response = client.get("/api/users/me", headers=auth_header())
    assert response.status_code == 200
    assert response.json() == {"user_id": "user_test123", "created_at": "2026-12-01T09:30:00Z"}


def test_user_id_comes_only_from_the_token(client, alpha):
    alpha.answers.append({"user_id": "user_test123", "created_at": CREATED})
    headers = {**auth_header(), "X-User-Id": "user_victim"}
    client.get("/api/users/me?user_id=user_victim", headers=headers)
    assert alpha.calls[0].params == {"user_id": "user_test123"}


def test_alpha_down_is_503(client, alpha):
    alpha.answers.append(DatabaseUnavailableError("alpha", "DPY-6005"))
    assert client.get("/api/users/me", headers=auth_header()).status_code == 503


# --- not signed in --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer"},
        {"Authorization": "Bearer not-a-token"},
        {"Authorization": f"Bearer {make_token(exp=int(time.time()) - 60)}"},
        {"Authorization": f"Bearer {make_token(azp='https://evil.example')}"},
    ],
)
def test_no_valid_token_is_401(client, alpha, headers):
    response = client.get("/api/users/me", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {
        "detail": "Sign-in required.",
        "request_id": response.headers["x-request-id"],
    }
    assert alpha.calls == []  # the database is never touched


def test_rejected_sign_in_is_logged_without_the_token(client):
    token = make_token(exp=int(time.time()) - 60)
    capture = _Capture()
    logger = logging.getLogger("app.core.security")
    logger.addHandler(capture)
    try:
        client.get("/api/users/me", headers={"Authorization": f"Bearer {token}"})
    finally:
        logger.removeHandler(capture)

    [record] = [r for r in capture.records if r.getMessage() == "sign-in rejected"]
    assert record.reason == "expired"
    assert token not in str([vars(r) for r in capture.records])


def test_without_clerk_settings_everything_is_401():
    app = create_app(Settings(_env_file=None, app_env="development", clerk_jwt_key=""))
    response = TestClient(app).get("/api/users/me", headers=auth_header())
    assert response.status_code == 401


def test_health_stays_public(client):
    assert client.get("/api/health").status_code == 200
