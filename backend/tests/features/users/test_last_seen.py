"""The last-seen day per founder (ANSWERS 123) and the founder lookups the admin dashboard uses.
Fakes only."""

from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.counters import FakeCounters
from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.features.consent.config import CONSENT_VERSION
from app.features.users import service
from app.features.users.service import CurrentUser
from app.main import create_app
from tests.clerk_test_keys import auth_header

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
NOW = datetime(2026, 12, 24, 20, 0, tzinfo=UTC)  # 01:30 on 25 December in India
TODAY_IST = date(2026, 12, 25)


def _updates(alpha: FakeDatabase) -> list:
    return [c for c in alpha.calls if c.sql.startswith("UPDATE users SET last_seen_on")]


async def test_the_first_visit_of_the_day_writes_the_india_date_once():
    alpha, counters = FakeDatabase(), FakeCounters()
    databases = Databases({"alpha": alpha})
    await service.mark_seen(databases, counters, ME, now=NOW)
    await service.mark_seen(databases, counters, ME, now=NOW)
    [update] = _updates(alpha)  # the second visit costs no database write
    assert update.params == {"user_id": "user_abc", "today": TODAY_IST}
    assert "last_seen_on < :today" in update.sql  # a late request never moves the day back
    assert counters.values == {"seen:user_abc:2026-12-25": 2}


async def test_redis_down_skips_the_day_and_never_fails():
    alpha = FakeDatabase()
    await service.mark_seen(Databases({"alpha": alpha}), FakeCounters(available=False), ME,
                            now=NOW)
    assert alpha.calls == []


async def test_counts_use_the_india_day_and_skip_deleted_accounts():
    alpha = FakeDatabase()
    alpha.answers.append({"founders": 12, "new_this_week": 3, "active_today": None})
    counts = await service.counts(Databases({"alpha": alpha}), now=NOW)
    assert (counts.founders, counts.new_this_week, counts.active_today) == (12, 3, 0)
    [query] = alpha.calls
    assert "deleted_at IS NULL" in query.sql
    assert query.params["today"] == TODAY_IST


async def test_founders_by_id_is_one_query_with_fixed_binds():
    alpha = FakeDatabase()
    alpha.answers.append([{"user_id": "user_abc", "created_at": NOW,
                           "last_seen_on": datetime(2026, 12, 25), "deleted_at": None}])
    records = await service.founders_by_id(Databases({"alpha": alpha}), ["user_abc", "user_x"])
    assert records["user_abc"].last_seen_on == TODAY_IST  # an Oracle DATE becomes a day
    [query] = alpha.calls
    assert (query.params["u0"], query.params["u1"], query.params["u19"]) == (
        "user_abc", "user_x", None)


async def test_founders_by_id_takes_at_most_20_and_none_costs_nothing():
    alpha = FakeDatabase()
    assert await service.founders_by_id(Databases({"alpha": alpha}), []) == {}
    assert alpha.calls == []
    with pytest.raises(ValueError):
        await service.founders_by_id(Databases({"alpha": alpha}), [f"user_{i}" for i in range(21)])


# --- the consent check records the day ---------------------------------------------------------


def _client(alpha, counters) -> TestClient:
    app = create_app(Settings(_env_file=None, app_env="production"))
    app.dependency_overrides[get_databases] = lambda: Databases({"alpha": alpha})
    app.dependency_overrides[get_counters] = lambda: counters
    return TestClient(app, headers=auth_header())


def test_opening_the_app_after_consent_records_the_day():
    alpha, counters = FakeDatabase(), FakeCounters()
    alpha.answers.append({"version": CONSENT_VERSION, "anonymised_use": False, "created_at": NOW})
    response = _client(alpha, counters).get("/api/consent")
    assert response.status_code == 200 and response.json()["accepted"] is True
    [update] = _updates(alpha)
    assert update.params["user_id"] == "user_test123"


def test_no_day_is_recorded_before_consent():
    alpha, counters = FakeDatabase(), FakeCounters()
    response = _client(alpha, counters).get("/api/consent")
    assert response.json()["accepted"] is False
    assert _updates(alpha) == [] and counters.values == {}
