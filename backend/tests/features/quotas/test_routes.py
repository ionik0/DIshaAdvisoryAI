"""GET /api/quotas/me."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.features.billing.service import FREE, active_plan
from app.features.consent.config import CONSENT_VERSION
from app.main import create_app
from tests.clerk_test_keys import auth_header

WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
CONSENTED = {"version": CONSENT_VERSION, "anonymised_use": False, "created_at": WHEN}


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def counters() -> FakeCounters:
    return FakeCounters()


@pytest.fixture
def app(alpha, counters):
    app = create_app(Settings(_env_file=None, app_env="production", fair_use_sessions_per_day=7))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    app.dependency_overrides[get_counters] = lambda: counters
    app.dependency_overrides[active_plan] = lambda: FREE  # reading the plan: tests/.../billing
    return app


def test_my_usage(app, alpha):
    alpha.answers.extend([CONSENTED, [{"kind": "board_session", "used": 1, "carried_in": 0}]])
    response = TestClient(app, headers=auth_header()).get("/api/quotas/me")
    assert response.status_code == 200
    body = response.json()
    assert body["plan"] == "free"
    assert body["allowances"][0]["left"] == 2
    assert body["fair_use"][0]["limit_per_day"] == 7  # from settings
    assert alpha.calls[-1].params["user_id"] == "user_test123"


def test_redis_down_is_503(app, alpha, counters):
    counters.available = False
    alpha.answers.extend([CONSENTED, []])
    response = TestClient(app, headers=auth_header()).get("/api/quotas/me")
    assert response.status_code == 503


def test_real_redis_wiring_when_redis_is_down_is_503(alpha):
    # No counters override: the app's own RedisCounters, pointed at a closed port (conftest.py).
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    app.dependency_overrides[active_plan] = lambda: FREE
    alpha.answers.extend([CONSENTED, []])
    response = TestClient(app, headers=auth_header()).get("/api/quotas/me")
    assert response.status_code == 503
    assert response.json()["detail"] == "Service temporarily unavailable."


def test_consent_required(app, alpha):
    alpha.answers.append(None)
    assert TestClient(app, headers=auth_header()).get("/api/quotas/me").status_code == 403


def test_sign_in_required(app, alpha):
    assert TestClient(app).get("/api/quotas/me").status_code == 401
    assert alpha.calls == []
