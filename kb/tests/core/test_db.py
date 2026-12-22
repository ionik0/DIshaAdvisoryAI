"""Database roles, fail-closed targets and SQL rules."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.db import UnsafeSqlError, check_list, check_write, configured_targets


def _settings(**values: str) -> Settings:
    return Settings(_env_file=None, app_env="development", **values)


def test_no_dsn_means_no_targets() -> None:
    assert configured_targets(_settings(db_kb_read_user="KB_READ")) == {}


def test_each_role_gets_its_own_user() -> None:
    targets = configured_targets(_settings(
        db_kb_dsn="h:1/kb", db_kb_read_user="KB_READ", db_kb_read_password="p1",
        db_kb_write_user="KB_WRITE", db_kb_write_password="p2",
    ))
    assert {role: t.user for role, t in targets.items()} == {"read": "KB_READ", "write": "KB_WRITE"}


def test_user_without_password_stops_startup() -> None:
    with pytest.raises(ValueError, match="DB_KB_READ_USER"):
        configured_targets(_settings(db_kb_dsn="h:1/kb", db_kb_read_user="KB_READ"))


@pytest.mark.parametrize("sql", [
    "DROP TABLE kb_chunks",
    "TRUNCATE TABLE kb_chunks",
    "DELETE FROM kb_chunks",
    "UPDATE kb_chunks SET approved = 0",
    "SELECT 1 FROM dual",
])
def test_unsafe_writes_are_refused(sql: str) -> None:
    with pytest.raises(UnsafeSqlError):
        check_write(sql)


def test_list_query_needs_a_row_limit() -> None:
    with pytest.raises(UnsafeSqlError):
        check_list("SELECT chunk_id FROM kb_chunks", 10)
    check_list("SELECT chunk_id FROM kb_chunks FETCH FIRST :limit ROWS ONLY", 10)


def test_missing_database_answers_503(client: TestClient) -> None:
    from fastapi import Depends

    from app.core.db import get_reader

    @client.app.get("/needs-db")
    async def needs_db(_=Depends(get_reader)) -> None:  # noqa: B008
        return None

    response = client.get("/needs-db")
    assert response.status_code == 503
    assert "kb" not in response.json()["detail"]


def test_the_test_schema_has_its_own_user_and_needs_a_password() -> None:
    targets = configured_targets(_settings(db_kb_dsn="h:1/kb", db_kb_test_user="KB_TEST",
                                           db_kb_test_password="pw"))
    assert targets["test"].user == "KB_TEST"
    with pytest.raises(ValueError, match="DB_KB_TEST_USER"):
        configured_targets(_settings(db_kb_dsn="h:1/kb", db_kb_test_user="KB_TEST"))


def test_an_empty_backup_folder_means_not_set_and_a_relative_one_is_refused() -> None:
    assert _settings(kb_backup_dir="").kb_backup_dir is None
    with pytest.raises(ValueError, match="absolute"):
        _settings(kb_backup_dir="backups")
