"""Migration rules (CLAUDE.md Rule 0): only add, never go back. No database is used."""

import importlib.util
import io
import re
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[2]
VERSIONS = sorted((BACKEND / "migrations").glob("*/versions/*.py"))

# Migrations allowed to remove or rename something. Add a file name here only in its own PR,
# after a backup, with the user's explicit yes (CLAUDE.md Rule 0).
APPROVED_DESTRUCTIVE: frozenset[str] = frozenset()

_DESTRUCTIVE = re.compile(
    r"drop_table|drop_column|rename_table|new_column_name|\bDROP\b|\bTRUNCATE\b|\bDELETE\b"
    r"|\bPURGE\b",
    re.IGNORECASE,
)


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("path", VERSIONS, ids=lambda p: p.name)
def test_migrations_only_add(path):
    if path.name in APPROVED_DESTRUCTIVE:
        pytest.skip("approved destructive migration")
    match = _DESTRUCTIVE.search(path.read_text(encoding="utf-8"))
    assert match is None, f"{path.name} contains {match.group()!r}; see CLAUDE.md Rule 0."


@pytest.mark.parametrize("path", VERSIONS, ids=lambda p: p.name)
def test_downgrade_is_turned_off(path):
    with pytest.raises(RuntimeError, match="Downgrades are turned off"):
        _load(path).downgrade()


@pytest.fixture(params=["alpha", "sessions", "maint"])
def scripts_copy(request) -> Iterator[Config]:
    """An Alembic config for a throwaway copy of one database's migrations, so the
    repo is not changed. Uses tempfile, not pytest's tmp_path, which was slow on Windows."""
    with tempfile.TemporaryDirectory() as folder:
        scripts = Path(folder) / request.param
        shutil.copytree(BACKEND / "migrations" / request.param, scripts)
        config = Config()
        config.set_main_option("script_location", str(scripts))
        config.set_main_option("path_separator", "os")
        yield config


def test_a_new_migration_only_adds_and_cannot_go_back(scripts_copy):
    script = command.revision(scripts_copy, message="probe")
    path = Path(script.path)

    assert _DESTRUCTIVE.search(path.read_text(encoding="utf-8")) is None
    with pytest.raises(RuntimeError, match="Downgrades are turned off"):
        _load(path).downgrade()


def test_offline_sql_needs_no_database(scripts_copy, capsys):
    command.upgrade(scripts_copy, "head", sql=True)

    sql = capsys.readouterr().out
    assert "CREATE TABLE alembic_version" in sql
    assert "INSERT INTO alembic_version" in sql


def test_full_schema_sql():
    """Every table so far, as Oracle SQL, without a database."""
    alpha = _sql("alpha")
    for table in ("users", "consent_records", "businesses", "chats"):
        assert f"CREATE TABLE {table} (" in alpha
    assert "CREATE TABLE messages (" in _sql("sessions")
    assert "CREATE TABLE deletion_records (" in _sql("maint")
    assert "ALTER TABLE verdicts ADD feedback VARCHAR2(10 CHAR)" in _sql("sessions")


def test_deletion_records_hold_an_id_a_kind_and_a_date_only():
    """The Maint DB's deletion records (privacy feature) keep nothing about the person."""
    sql = _sql("maint")
    table = sql[sql.index("CREATE TABLE deletion_records ("):]
    table = table[: table.index("/")]
    assert "subject_id VARCHAR2(64 CHAR) NOT NULL" in table
    assert "kind VARCHAR2(10 CHAR) NOT NULL" in table
    assert "removed_at TIMESTAMP WITH TIME ZONE NOT NULL" in table
    assert table.count(" NOT NULL") == 3  # three columns, nothing else


def _sql(section: str) -> str:
    buffer = io.StringIO()
    config = Config(str(BACKEND / "alembic.ini"), ini_section=section, stdout=buffer)
    config.output_buffer = buffer
    command.upgrade(config, "head", sql=True)
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("section", "env"),
    [("alpha", "DB_ALPHA"), ("sessions", "DB_SESSIONS"), ("maint", "DB_MAINT")],
)
def test_online_migration_without_database_settings_stops(section, env):
    config = Config(str(BACKEND / "alembic.ini"), ini_section=section)
    with pytest.raises(SystemExit, match=f"Set {env}_DSN"):
        command.upgrade(config, "head")  # tests blank every DB_* setting (conftest.py)


def test_no_stage_columns_are_left():
    """Stages were removed (2026-12-03); the rewritten migrations must not bring them back."""
    sql = _sql("alpha") + _sql("sessions") + _sql("maint")
    assert "stage" not in sql.lower()


def test_no_command_runs_without_naming_the_database():
    config = Config(str(BACKEND / "alembic.ini"))  # no --name: no [alembic] section
    with pytest.raises(Exception, match="script_location"):
        command.upgrade(config, "head", sql=True)
