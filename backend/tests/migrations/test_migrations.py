"""Migration rules (CLAUDE.md Rule 0): only add, never go back. No database is used."""

import importlib.util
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


@pytest.fixture
def alpha_copy() -> Iterator[Config]:
    """An Alembic config for a throwaway copy of migrations/alpha, so the repo is not changed.

    Uses tempfile, not pytest's tmp_path, which was slow to set up on Windows.
    """
    with tempfile.TemporaryDirectory() as folder:
        scripts = Path(folder) / "alpha"
        shutil.copytree(BACKEND / "migrations" / "alpha", scripts)
        config = Config()
        config.set_main_option("script_location", str(scripts))
        config.set_main_option("path_separator", "os")
        yield config


def test_a_new_migration_only_adds_and_cannot_go_back(alpha_copy):
    script = command.revision(alpha_copy, message="probe")
    path = Path(script.path)

    assert _DESTRUCTIVE.search(path.read_text(encoding="utf-8")) is None
    with pytest.raises(RuntimeError, match="Downgrades are turned off"):
        _load(path).downgrade()


def test_offline_sql_needs_no_database(alpha_copy, capsys):
    config = alpha_copy
    command.revision(config, message="probe")

    command.upgrade(config, "head", sql=True)

    sql = capsys.readouterr().out
    assert "CREATE TABLE alembic_version" in sql
    assert "INSERT INTO alembic_version" in sql


def test_no_command_runs_without_naming_the_database():
    config = Config(str(BACKEND / "alembic.ini"))  # no --name: no [alembic] section
    with pytest.raises(Exception, match="script_location"):
        command.upgrade(config, "head", sql=True)
