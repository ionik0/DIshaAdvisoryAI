"""Startup wiring: open each configured database, check it, log the result."""

import logging

import pytest

from app.adapters.fake.database import Call, FakeDatabase
from app.core import container
from app.core.config import Settings
from app.core.db import DatabaseUnavailableError
from app.core.ports import LLMBusyError

ALPHA = {
    "db_alpha_dsn": "dbhost.example:1521/FREEPDB1",
    "db_alpha_user": "alpha_app",
    "db_alpha_password": "pw-secret-9",
}


@pytest.fixture
def fakes(monkeypatch) -> dict[str, FakeDatabase]:
    """Swap the Oracle adapter for fakes, one per database opened."""
    made: dict[str, FakeDatabase] = {}

    def fake_oracle(name, target, settings):
        made[name] = FakeDatabase()
        return made[name]

    monkeypatch.setattr(container, "OracleDatabase", fake_oracle)
    return made


@pytest.mark.anyio
async def test_opens_and_checks_each_configured_database(fakes, caplog):
    caplog.set_level(logging.INFO, logger="app.core.container")
    databases = await container.open_databases(Settings(_env_file=None, **ALPHA))

    assert databases.get("alpha") is fakes["alpha"]
    assert fakes["alpha"].calls == [Call("fetch_one", "SELECT 1 AS ok FROM dual", {})]
    with pytest.raises(DatabaseUnavailableError):
        databases.get("sessions")
    messages = [r.getMessage() for r in caplog.records]
    assert "database ready" in messages
    assert "databases not set up here" in messages
    assert "dbhost" not in caplog.text and "pw-secret-9" not in caplog.text


@pytest.mark.anyio
async def test_a_database_that_is_down_does_not_stop_startup(fakes, monkeypatch, caplog):
    def down(name, target, settings):
        fake = FakeDatabase()
        fake.answers.append(DatabaseUnavailableError(name, "DPY-6005"))
        return fake

    monkeypatch.setattr(container, "OracleDatabase", down)
    databases = await container.open_databases(Settings(_env_file=None, **ALPHA))

    assert databases.get("alpha") is not None
    [warning] = [r for r in caplog.records if r.getMessage() == "database not reachable"]
    assert warning.db == "alpha" and warning.reason == "DPY-6005"


def test_counters_use_redis_when_a_url_is_set():
    counters = container.build_counters(Settings(_env_file=None, redis_url="redis://localhost:1/0"))
    assert isinstance(counters, container.RedisCounters)


def test_counters_in_memory_without_a_url_in_development():
    settings = Settings(_env_file=None, app_env="development", redis_url="")
    assert isinstance(container.build_counters(settings), container.FakeCounters)


@pytest.mark.anyio
async def test_check_counters_logs_ready_or_not(caplog):
    caplog.set_level(logging.INFO, logger="app.core.container")
    await container.check_counters(container.FakeCounters())
    await container.check_counters(container.FakeCounters(available=False))
    messages = [r.getMessage() for r in caplog.records]
    assert "redis ready" in messages and "redis not reachable" in messages


def _llm_settings(groq: str, bedrock: str) -> Settings:
    return Settings(
        _env_file=None, app_env="development", groq_api_key=groq, bedrock_api_key=bedrock
    )


@pytest.mark.anyio
async def test_only_groq_gives_a_router_that_refuses_paid_models():
    llm = container.build_llm(_llm_settings(groq="gsk_test", bedrock=""))
    assert isinstance(llm, container.ModelRouter)
    with pytest.raises(LLMBusyError):  # no network: refused before any call
        await llm.complete("in.anthropic.claude-sonnet-5", "s", "u", 10, json_mode=True)
    await llm.close()


@pytest.mark.anyio
async def test_both_keys_give_a_router():
    llm = container.build_llm(_llm_settings(groq="gsk_test", bedrock="bedrock_test"))
    assert isinstance(llm, container.ModelRouter)
    await llm.close()


def test_no_model_keys_means_no_llm(caplog):
    assert container.build_llm(_llm_settings(groq="", bedrock="")) is None
    messages = [r.getMessage() for r in caplog.records]
    assert "BEDROCK_API_KEY is empty: paid plans' boards answer 503" in messages


@pytest.mark.anyio
async def test_nothing_set_up_opens_nothing(fakes):
    databases = await container.open_databases(Settings(_env_file=None))
    assert fakes == {}
    with pytest.raises(DatabaseUnavailableError):
        databases.get("alpha")
