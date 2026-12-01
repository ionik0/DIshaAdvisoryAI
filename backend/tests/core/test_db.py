"""core/db.py: logical names, pools, health, shutdown and the test-DB guard. Fakes only."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app.adapters.fake.db import FakeDatabase
from app.core.config import Settings
from app.core.db import (
    STAGE_DBS,
    DatabaseNotConfiguredError,
    DatabaseRegistry,
    LogicalDB,
    NotATestDatabaseError,
    assert_test_dsn,
    dsn_for,
    get_registry,
)
from app.main import create_app

ALPHA_URL = "oracle+oracledb://DISHA_ALPHA:secret-pw@alpha-host:1521/?service_name=FREEPDB1"
STAGE1_URL = "oracle+oracledb://DISHA_STAGE:secret-pw@stage-host:1521/?service_name=DB1"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {"db_adapter": "fake"}
    values.update(overrides)
    return Settings(_env_file=None, **values)


def test_logical_names_match_architecture_doc() -> None:
    assert [db.value for db in LogicalDB] == [
        "alpha", "stage1", "stage2", "stage3", "stage4", "maint",
    ]
    assert [db.value for db in STAGE_DBS] == ["stage1", "stage2", "stage3", "stage4"]


def test_dsn_for_reads_each_env_var_and_treats_blank_as_unset() -> None:
    settings = make_settings(db_alpha_dsn=ALPHA_URL, db_maint_dsn="   ")
    assert dsn_for(settings, "alpha") == ALPHA_URL
    assert dsn_for(settings, LogicalDB.MAINT) is None
    assert dsn_for(settings, "stage1") is None


def test_unknown_name_is_rejected() -> None:
    registry = DatabaseRegistry(make_settings())
    with pytest.raises(ValueError, match="Unknown database 'kb'"):
        registry.get("kb")


def test_missing_dsn_names_the_env_var() -> None:
    registry = DatabaseRegistry(make_settings())
    with pytest.raises(DatabaseNotConfiguredError, match="DB_STAGE3_DSN"):
        registry.get("stage3")


def test_unknown_adapter_is_rejected() -> None:
    registry = DatabaseRegistry(make_settings(db_adapter="postgres", db_alpha_dsn=ALPHA_URL))
    with pytest.raises(ValueError, match="Unknown DB_ADAPTER"):
        registry.get("alpha")


def test_pool_is_created_once_and_reused() -> None:
    registry = DatabaseRegistry(make_settings(db_alpha_dsn=ALPHA_URL))
    first = registry.get("alpha")
    assert isinstance(first, FakeDatabase)
    assert first.dsn == ALPHA_URL
    assert registry.get(LogicalDB.ALPHA) is first


def test_pool_min_above_max_is_rejected() -> None:
    with pytest.raises(ValueError, match="DB_POOL_MIN"):
        make_settings(db_pool_min=6, db_pool_max=5)


def test_password_is_not_shown_in_settings() -> None:
    settings = make_settings(db_alpha_dsn=ALPHA_URL)
    assert "secret-pw" not in repr(settings)
    assert "secret-pw" not in str(settings.db_alpha_dsn)


def test_check_all_reports_ok_down_and_not_configured() -> None:
    registry = DatabaseRegistry(make_settings(db_alpha_dsn=ALPHA_URL, db_stage1_dsn=STAGE1_URL))
    stage1 = registry.get("stage1")
    assert isinstance(stage1, FakeDatabase)
    stage1.healthy = False

    status = asyncio.run(registry.check_all())

    assert status == {
        "alpha": "ok",
        "stage1": "down",
        "stage2": "not_configured",
        "stage3": "not_configured",
        "stage4": "not_configured",
        "maint": "not_configured",
    }


def test_close_all_closes_every_open_pool_and_is_repeatable() -> None:
    registry = DatabaseRegistry(make_settings(db_alpha_dsn=ALPHA_URL, db_stage1_dsn=STAGE1_URL))
    alpha, stage1 = registry.get("alpha"), registry.get("stage1")

    asyncio.run(registry.close_all())
    asyncio.run(registry.close_all())

    assert isinstance(alpha, FakeDatabase) and alpha.closed
    assert isinstance(stage1, FakeDatabase) and stage1.closed
    assert registry.get("alpha") is not alpha  # a new pool after close


def test_transaction_marks_commit_only_on_success() -> None:
    registry = DatabaseRegistry(make_settings(db_alpha_dsn=ALPHA_URL))
    db = registry.get("alpha")

    async def ok() -> None:
        async with db.transaction() as conn:
            await conn.execute("SELECT 1 FROM DUAL")

    async def fails() -> None:
        async with db.transaction() as conn:
            await conn.execute("SELECT 1 FROM DUAL")
            raise RuntimeError("boom")

    asyncio.run(ok())
    with pytest.raises(RuntimeError):
        asyncio.run(fails())
    assert isinstance(db, FakeDatabase)
    assert [c.committed for c in db.connections] == [True, False]


# --- Test-DB guard (Rule 0) ---


def test_guard_allows_a_test_schema() -> None:
    assert_test_dsn("oracle+oracledb://DISHA_TEST:pw@localhost:1521/?service_name=FREEPDB1",
                    make_settings())


def test_guard_accepts_lower_case_schema() -> None:
    assert_test_dsn("oracle+oracledb://disha_test:pw@localhost:1521/?service_name=FREEPDB1",
                    make_settings())


@pytest.mark.parametrize(
    "url",
    [
        ALPHA_URL,                                                  # a real schema
        "oracle+oracledb://localhost:1521/?service_name=FREEPDB1",  # no schema at all
        "oracle+oracledb://TEST_DISHA:pw@localhost:1521/",          # _TEST must be the ending
        "not a url",
    ],
)
def test_guard_refuses_anything_not_clearly_a_test_schema(url: str) -> None:
    with pytest.raises(NotATestDatabaseError):
        assert_test_dsn(url, make_settings())


def test_guard_refuses_a_configured_real_database_even_if_named_test() -> None:
    url = "oracle+oracledb://ALPHA_TEST:pw@alpha-host:1521/?service_name=FREEPDB1"
    with pytest.raises(NotATestDatabaseError, match="configured 'alpha'"):
        assert_test_dsn(url, make_settings(db_alpha_dsn=url))


# --- GET /api/health/db ---


def test_health_db_endpoint_shows_status_without_hosts() -> None:
    registry = DatabaseRegistry(make_settings(db_alpha_dsn=ALPHA_URL))
    api = create_app()
    api.dependency_overrides[get_registry] = lambda: registry

    response = TestClient(api).get("/api/health/db")

    assert response.status_code == 200
    body = response.json()
    assert body["alpha"] == "ok"
    assert body["maint"] == "not_configured"
    assert "alpha-host" not in response.text
    assert "secret-pw" not in response.text
