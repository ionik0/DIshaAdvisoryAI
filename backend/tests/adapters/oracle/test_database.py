"""The Oracle adapter, tested with a stand-in pool: no database, no network."""

from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import oracledb
import pytest
from pydantic import SecretStr

from app.adapters.oracle import database as oracle_module
from app.adapters.oracle.database import OracleDatabase
from app.core.config import Settings
from app.core.db import DatabaseUnavailableError, DbTarget, DuplicateRowError, UnsafeSqlError

pytestmark = pytest.mark.anyio

LIST = "SELECT n FROM t WHERE b = :b FETCH FIRST :limit ROWS ONLY"


class _Cursor:
    def __init__(self, columns, rows, rowcount=0):
        # A column is a name, or a (name, Oracle type) pair.
        pairs = [c if isinstance(c, tuple) else (c, None) for c in columns]
        self.description = [SimpleNamespace(name=n, type=t) for n, t in pairs]
        self.rows = rows
        self.rowcount = rowcount
        self.prefetchrows = 2
        self.arraysize = 100
        self.executed = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return None

    async def execute(self, sql, params, **options):
        self.executed.append((sql, params, options))

    async def executemany(self, sql, rows):
        self.executed.append((sql, rows, {}))

    async def fetchone(self):
        return self.rows[0] if self.rows else None

    async def fetchall(self):
        return self.rows


class _Connection:
    def __init__(self, cursor):
        self._cursor = cursor
        self.call_timeout = 0
        self.autocommit = False
        self.closed = False

    def cursor(self):
        return self._cursor

    async def close(self):
        self.closed = True


class _Pool:
    def __init__(self, connection=None, error=None):
        self.connection = connection
        self.error = error
        self.acquired = 0
        self.closed_with_force = None

    async def acquire(self):
        self.acquired += 1
        if self.error is not None:
            raise self.error
        return self.connection

    async def close(self, force=False):
        self.closed_with_force = force


def _make(monkeypatch, pool, **settings):
    created = {}

    def fake_create_pool_async(**kwargs):
        created.update(kwargs)
        return pool

    monkeypatch.setattr(oracle_module.oracledb, "create_pool_async", fake_create_pool_async)
    target = DbTarget(dsn="dbhost:1521/FREEPDB1", user="alpha_app", password=SecretStr("pw-9"))
    return OracleDatabase("alpha", target, Settings(_env_file=None, **settings)), created


def _with_rows(columns, rows, rowcount=0):
    cursor = _Cursor(columns, rows, rowcount)
    connection = _Connection(cursor)
    return _Pool(connection), connection, cursor


# --- pool settings --------------------------------------------------------------------------


async def test_pool_is_small_with_time_limits(monkeypatch):
    _, created = _make(monkeypatch, _Pool(), db_pool_max=3, db_timeout_s=2.5)
    assert created["dsn"] == "dbhost:1521/FREEPDB1"
    assert created["user"] == "alpha_app"
    assert created["password"] == "pw-9"
    assert (created["min"], created["max"]) == (1, 3)
    assert created["getmode"] == oracledb.POOL_GETMODE_TIMEDWAIT
    assert created["wait_timeout"] == 2500
    assert created["tcp_connect_timeout"] == 2.5


# --- reads ----------------------------------------------------------------------------------


async def test_fetch_one_returns_a_dict_with_decimals(monkeypatch):
    pool, connection, cursor = _with_rows(["USER_ID", "BALANCE"], [("u1", Decimal("2.35"))])
    db, _ = _make(monkeypatch, pool, db_call_timeout_s=3)

    row = await db.fetch_one("SELECT user_id, balance FROM t WHERE user_id = :id", {"id": "u1"})

    assert row == {"user_id": "u1", "balance": Decimal("2.35")}
    sql, params, options = cursor.executed[0]
    assert params == {"id": "u1"}
    assert options == {"fetch_decimals": True, "fetch_lobs": False}
    assert connection.call_timeout == 3000
    assert connection.closed  # back to the pool


async def test_fetch_one_no_row(monkeypatch):
    pool, _, _ = _with_rows(["A"], [])
    db, _ = _make(monkeypatch, pool)
    assert await db.fetch_one("SELECT a FROM t WHERE a = :a", {"a": 1}) is None


async def test_fetch_all_binds_the_limit_and_fetches_in_one_round_trip(monkeypatch):
    pool, _, cursor = _with_rows(["N"], [(1,), (2,)])
    db, _ = _make(monkeypatch, pool)

    rows = await db.fetch_all(LIST, {"b": "b1"}, limit=25)

    assert rows == [{"n": 1}, {"n": 2}]
    assert cursor.executed[0][1] == {"b": "b1", "limit": 25}
    assert (cursor.prefetchrows, cursor.arraysize) == (26, 25)


# --- time zones -----------------------------------------------------------------------------

IST = timezone(timedelta(hours=5, minutes=30))


async def test_times_with_a_zone_come_back_as_utc(monkeypatch):
    # The driver drops the zone; comparing such a time with a UTC one would crash.
    plain = datetime(2026, 12, 21, 17, 52)
    columns = [("DELETED_AT", oracledb.DB_TYPE_TIMESTAMP_TZ),
               ("RESTORED_AT", oracledb.DB_TYPE_TIMESTAMP_TZ),
               ("PAID_AT", oracledb.DB_TYPE_TIMESTAMP)]
    pool, _, _ = _with_rows(columns, [(plain, None, plain)])
    db, _ = _make(monkeypatch, pool)
    expected = {
        "deleted_at": plain.replace(tzinfo=UTC), "restored_at": None, "paid_at": plain
    }
    assert await db.fetch_one("SELECT x FROM t WHERE a = :a", {"a": 1}) == expected
    assert await db.fetch_all(LIST, {"b": 1}, limit=5) == [expected]


async def test_times_are_sent_as_utc(monkeypatch):
    pool, _, cursor = _with_rows([], [])
    db, _ = _make(monkeypatch, pool)
    india = datetime(2026, 12, 21, 23, 22, tzinfo=IST)
    utc = datetime(2026, 12, 21, 17, 52)
    params = {"at": india, "plain": utc, "day": date(2026, 12, 21), "n": 1}
    sent = {"at": utc, "plain": utc, "day": date(2026, 12, 21), "n": 1}

    await db.fetch_one("SELECT x FROM t WHERE a = :at", params)
    await db.fetch_all(LIST, params, limit=5)
    await db.execute("UPDATE t SET a = :at WHERE n = :n", params)
    await db.execute_many("INSERT INTO t (a) VALUES (:at)", [params])

    assert [executed[1] for executed in cursor.executed] == [
        sent, {**sent, "limit": 5}, sent, [sent]
    ]
    assert params["at"] is india  # the caller's own values are not changed


async def test_every_new_connection_is_set_to_utc(monkeypatch):
    _, created = _make(monkeypatch, _Pool())
    statements = []

    class PlainCursor:
        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return None

        async def execute(self, sql):
            statements.append(sql)

    await created["session_callback"](SimpleNamespace(cursor=PlainCursor), None)
    assert statements == ["ALTER SESSION SET TIME_ZONE = '+00:00'"]


# --- writes ---------------------------------------------------------------------------------


async def test_execute_commits_in_the_same_round_trip(monkeypatch):
    pool, connection, cursor = _with_rows([], [], rowcount=1)
    db, _ = _make(monkeypatch, pool)

    changed = await db.execute("UPDATE t SET a = :a WHERE b = :b", {"a": 1, "b": 2})

    assert changed == 1
    assert connection.autocommit is True
    assert cursor.executed[0][:2] == ("UPDATE t SET a = :a WHERE b = :b", {"a": 1, "b": 2})


async def test_execute_many(monkeypatch):
    pool, _, cursor = _with_rows([], [], rowcount=2)
    db, _ = _make(monkeypatch, pool)
    rows = [{"a": 1}, {"a": 2}]
    assert await db.execute_many("INSERT INTO t (a) VALUES (:a)", rows) == 2
    assert cursor.executed[0][1] == rows


async def test_execute_many_with_no_rows_skips_the_database(monkeypatch):
    pool, _, _ = _with_rows([], [])
    db, _ = _make(monkeypatch, pool)
    assert await db.execute_many("INSERT INTO t (a) VALUES (:a)", []) == 0
    assert pool.acquired == 0


# --- safety ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("fetch_one", ("DELETE FROM t WHERE a = :a", {"a": 1})),
        ("fetch_all", ("SELECT a FROM t", {}, 10)),
        ("execute", ("DROP TABLE t", {})),
        ("execute", ("DELETE FROM t", {})),
        ("execute_many", ("TRUNCATE TABLE t", [{"a": 1}])),
    ],
)
async def test_unsafe_sql_never_reaches_the_database(monkeypatch, method, args):
    pool, _, _ = _with_rows([], [])
    db, _ = _make(monkeypatch, pool)
    with pytest.raises(UnsafeSqlError):
        await getattr(db, method)(*args)
    assert pool.acquired == 0


async def test_no_connection_is_503_with_only_the_error_code(monkeypatch):
    error = oracledb.DatabaseError(SimpleNamespace(full_code="ORA-01017", message="at dbhost"))
    db, _ = _make(monkeypatch, _Pool(error=error))
    with pytest.raises(DatabaseUnavailableError) as raised:
        await db.fetch_one("SELECT 1 FROM dual", {})
    assert raised.value.reason == "ORA-01017"
    assert "dbhost" not in str(raised.value)


async def test_error_without_details_has_a_plain_reason(monkeypatch):
    db, _ = _make(monkeypatch, _Pool(error=oracledb.DatabaseError()))
    with pytest.raises(DatabaseUnavailableError) as raised:
        await db.fetch_one("SELECT 1 FROM dual", {})
    assert raised.value.reason == "unknown"


async def test_connection_goes_back_to_the_pool_after_an_error(monkeypatch):
    pool, connection, cursor = _with_rows([], [])

    async def broken(*args, **kwargs):
        raise oracledb.DatabaseError("ORA-00942")

    cursor.execute = broken
    db, _ = _make(monkeypatch, pool)
    with pytest.raises(oracledb.DatabaseError):
        await db.execute("INSERT INTO t (a) VALUES (:a)", {"a": 1})
    assert connection.closed


async def test_unique_key_clash_becomes_duplicate_row(monkeypatch):
    pool, _, cursor = _with_rows([], [])

    async def clash(*args, **kwargs):
        raise oracledb.IntegrityError(SimpleNamespace(full_code="ORA-00001", message="x"))

    cursor.execute = clash
    db, _ = _make(monkeypatch, pool)
    with pytest.raises(DuplicateRowError):
        await db.execute("INSERT INTO t (a) VALUES (:a)", {"a": 1})


async def test_other_integrity_errors_are_not_hidden(monkeypatch):
    pool, _, cursor = _with_rows([], [])

    async def missing_parent(*args, **kwargs):
        raise oracledb.IntegrityError(SimpleNamespace(full_code="ORA-02291", message="x"))

    cursor.execute = missing_parent
    db, _ = _make(monkeypatch, pool)
    with pytest.raises(oracledb.IntegrityError):
        await db.execute("INSERT INTO t (a) VALUES (:a)", {"a": 1})


async def test_close_closes_the_pool(monkeypatch):
    pool = _Pool()
    db, _ = _make(monkeypatch, pool)
    await db.close()
    assert pool.closed_with_force is True


async def test_real_driver_unreachable_database_is_503():
    """The real driver, pointed at a closed local port: no database, no outside network."""
    target = DbTarget(dsn="127.0.0.1:9/NONE", user="nobody_test", password=SecretStr("x"))
    settings = Settings(_env_file=None, db_timeout_s=2)
    db = OracleDatabase("alpha", target, settings)
    try:
        with pytest.raises(DatabaseUnavailableError) as raised:
            await db.fetch_one("SELECT 1 FROM dual", {})
        assert raised.value.reason.startswith(("DPY-", "ORA-"))
    finally:
        await db.close()
