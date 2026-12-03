"""Logical database names, their settings, the registry and the SQL rules."""

from typing import get_args

import pytest
from pydantic import SecretStr

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import (
    DB_NAMES,
    MAX_ROWS,
    Databases,
    DatabaseUnavailableError,
    DbName,
    UnsafeSqlError,
    check_list,
    check_read,
    check_write,
    configured_targets,
)

# --- settings -> targets --------------------------------------------------------------------


def test_names_match_the_type():
    assert set(get_args(DbName)) == DB_NAMES


def test_nothing_set_up_by_default():
    assert configured_targets(Settings(_env_file=None)) == {}


def test_every_name_can_be_set_up():
    values = {}
    for name in DB_NAMES:
        values[f"db_{name}_dsn"] = f"{name}-host:1521/FREEPDB1"
        values[f"db_{name}_user"] = f"{name}_app"
        values[f"db_{name}_password"] = "pw-123"
    targets = configured_targets(Settings(_env_file=None, **values))
    assert set(targets) == DB_NAMES
    assert targets["sessions"].dsn == "sessions-host:1521/FREEPDB1"
    assert targets["sessions"].user == "sessions_app"
    assert targets["sessions"].password == SecretStr("pw-123")


@pytest.mark.parametrize(
    ("user", "password"), [("", "pw-secret-9"), ("alpha_app", ""), ("", "")]
)
def test_dsn_without_user_or_password_stops_startup(user, password):
    settings = Settings(
        _env_file=None, db_alpha_dsn="h:1521/p", db_alpha_user=user, db_alpha_password=password
    )
    with pytest.raises(ValueError, match="DB_ALPHA_USER and DB_ALPHA_PASSWORD") as error:
        configured_targets(settings)
    assert "pw-secret-9" not in str(error.value)


def test_password_is_hidden_when_printed():
    settings = Settings(_env_file=None, db_alpha_password="pw-secret-9")
    assert "pw-secret-9" not in repr(settings)
    assert "pw-secret-9" not in str(settings.model_dump())


@pytest.mark.parametrize("value", [0, 6])
def test_pool_size_is_kept_small(value):
    with pytest.raises(ValueError):
        Settings(_env_file=None, db_pool_max=value)


# --- registry -------------------------------------------------------------------------------


def test_get_returns_the_database():
    fake = FakeDatabase()
    assert Databases({"alpha": fake}).get("alpha") is fake


def test_get_not_set_up_is_unavailable():
    with pytest.raises(DatabaseUnavailableError, match="sessions") as error:
        Databases({}).get("sessions")
    assert error.value.reason == "not set up here"


def test_get_unknown_name_is_a_bug():
    with pytest.raises(ValueError, match="Unknown database name 'kb'"):
        Databases({}).get("kb")  # type: ignore[arg-type]


@pytest.mark.anyio
async def test_close_closes_every_database():
    alpha, sessions = FakeDatabase(), FakeDatabase()
    await Databases({"alpha": alpha, "sessions": sessions}).close()
    assert alpha.closed and sessions.closed


# --- SQL rules ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT name FROM users WHERE user_id = :user_id",
        "  select 1 from dual",
        "WITH b AS (SELECT * FROM businesses WHERE user_id = :u) SELECT COUNT(*) FROM b",
    ],
)
def test_reads_allowed(sql):
    check_read(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM users WHERE user_id = :user_id",
        "DROP TABLE users",
        "BEGIN NULL; END;",
        "-- comment first\nSELECT 1 FROM dual",
        "",
    ],
)
def test_reads_refused(sql):
    with pytest.raises(UnsafeSqlError):
        check_read(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT chat_id FROM chats WHERE business_id = :b ORDER BY created_at "
        "FETCH FIRST :limit ROWS ONLY",
        "SELECT chat_id FROM chats WHERE business_id = :b ORDER BY created_at "
        "OFFSET :offset ROWS FETCH NEXT :limit ROWS ONLY",
    ],
)
def test_lists_allowed(sql):
    check_list(sql, 50)


@pytest.mark.parametrize(
    ("sql", "limit", "text"),
    [
        ("SELECT chat_id FROM chats WHERE business_id = :b", 50, "FETCH FIRST :limit"),
        ("SELECT chat_id FROM chats FETCH FIRST 10 ROWS ONLY", 10, "FETCH FIRST :limit"),
        ("SELECT chat_id FROM chats FETCH FIRST :limit ROWS ONLY", 0, "between 1 and"),
        ("SELECT chat_id FROM chats FETCH FIRST :limit ROWS ONLY", MAX_ROWS + 1, "between"),
        ("DELETE FROM chats WHERE chat_id = :c FETCH FIRST :limit ROWS ONLY", 1, "SELECT"),
    ],
)
def test_lists_refused(sql, limit, text):
    with pytest.raises(UnsafeSqlError, match=text):
        check_list(sql, limit)


@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO users (user_id, name) VALUES (:user_id, :name)",
        "UPDATE businesses SET name = :name WHERE business_id = :business_id",
        "delete from pending_facts where business_id = :b and fact_id = :f",
        "MERGE INTO users u USING dual ON (u.user_id = :id) "
        "WHEN NOT MATCHED THEN INSERT (user_id) VALUES (:id)",
    ],
)
def test_writes_allowed(sql):
    check_write(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE users SET plan = :plan",
        "DELETE FROM users",
        "DROP TABLE users",
        "TRUNCATE TABLE users",
        "ALTER TABLE users ADD (x NUMBER)",
        "CREATE TABLE x (id NUMBER)",
        "GRANT SELECT ON users TO PUBLIC",
        "BEGIN EXECUTE IMMEDIATE 'DROP TABLE users'; END;",
        "SELECT 1 FROM dual",
    ],
)
def test_writes_refused(sql):
    with pytest.raises(UnsafeSqlError):
        check_write(sql)
