"""The deletion job's command line: dry run by default, --apply needed, IDs checked. Fakes only."""

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.config import Settings
from app.core.db import Databases
from app.features.privacy import purge
from app.features.privacy.models import PurgeReport


@pytest.fixture
def calls(monkeypatch):
    """Replaces the real databases, Clerk and the service with recorders."""
    seen: dict[str, object] = {}
    databases = Databases({"alpha": FakeDatabase()})

    async def open_databases(settings):
        return databases

    async def fake_purge(dbs, accounts, apply):
        seen["purge_apply"] = apply
        return PurgeReport(applied=apply, businesses=1, rows={"messages": 3})

    async def fake_restore_business(dbs, business_id):
        seen["restore_business"] = business_id
        return "Restored."

    async def fake_restore_account(dbs, user_id):
        seen["restore_account"] = user_id
        return "Restored, with 0 businesses."

    monkeypatch.setattr(purge, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(purge, "open_databases", open_databases)
    monkeypatch.setattr(purge, "build_account_directory", lambda settings: None)
    monkeypatch.setattr(purge.service, "purge", fake_purge)
    monkeypatch.setattr(purge.service, "restore_business", fake_restore_business)
    monkeypatch.setattr(purge.service, "restore_account", fake_restore_account)
    return seen


@pytest.mark.parametrize("argv", [["due"], ["run"]])
def test_without_apply_it_is_a_dry_run(calls, capsys, argv):
    assert purge.main(argv) == 0
    assert calls["purge_apply"] is False
    assert "dry run" in capsys.readouterr().out


def test_apply_removes(calls, capsys):
    assert purge.main(["run", "--apply"]) == 0
    assert calls["purge_apply"] is True
    out = capsys.readouterr().out
    assert "Removed: 1 businesses" in out and "messages: 3 rows" in out


def test_restore_commands_check_the_id(calls, capsys):
    assert purge.main(["restore-business", "b" * 32]) == 0
    assert calls["restore_business"] == "b" * 32
    assert purge.main(["restore-account", "user_abc123"]) == 0
    assert calls["restore_account"] == "user_abc123"
    assert purge.main(["restore-business", "' OR 1=1 --"]) == 2
    assert purge.main(["restore-account", "admin"]) == 2


def test_a_command_is_required(calls):
    with pytest.raises(SystemExit):
        purge.main([])
