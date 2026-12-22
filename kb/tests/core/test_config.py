"""Fail closed: unsafe production settings stop the service at startup."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

SAFE = {
    "app_env": "production",  # conftest sets development for every other test
    "kb_api_key": "k" * 43,
    "db_kb_dsn": "dbhost:1522/kb_tp",
    "db_kb_read_user": "KB_READ",
    "db_kb_write_user": "KB_WRITE",
}


def test_defaults_are_production() -> None:
    assert Settings.model_fields["app_env"].default == "production"


def test_safe_production_settings_start() -> None:
    assert Settings(_env_file=None, **SAFE).is_production


def test_production_refuses_short_key() -> None:
    with pytest.raises(ValidationError, match="KB_API_KEY"):
        Settings(_env_file=None, **{**SAFE, "kb_api_key": "short"})


def test_production_refuses_missing_database() -> None:
    with pytest.raises(ValidationError, match="DB_KB_DSN"):
        Settings(_env_file=None, **{**SAFE, "db_kb_dsn": ""})


def test_error_does_not_print_secrets() -> None:
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, **{**SAFE, "kb_api_key": "short-secret-value"})
    assert "short-secret-value" not in str(error.value)


def test_production_turns_docs_off() -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app(Settings(_env_file=None, **SAFE), open_db=False)) as client:
        assert client.get("/docs").status_code == 404
        assert "Strict-Transport-Security" in client.get("/health").headers
