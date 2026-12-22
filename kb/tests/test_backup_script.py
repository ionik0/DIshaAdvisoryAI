"""kb_backup.py create: a backup is uploaded only after it reads back, into its daily or weekly
folder; old local copies leave the disk only once uploaded; every failure shows (ANSWERS 116,
119, 120)."""

import datetime as dt
from pathlib import Path

import pytest

from app.adapters.fake.store import FakeBackupStore
from app.core.ports import StoreError
from app.features.backup import service
from app.features.backup.sealed import new_key, read_key
from scripts import kb_backup
from tests.features.backup.test_service import owner_db

pytestmark = pytest.mark.anyio
KEY = read_key(new_key())
NOW = dt.datetime(2026, 12, 21, 20, 30)
TODAY = dt.date(2026, 12, 22)  # India date: already the next day at 20:30 UTC


def backups(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.dkb"))  # noqa: ASYNC240 (test only)


async def test_a_good_night_backs_up_checks_and_uploads(tmp_path: Path) -> None:
    store = FakeBackupStore()
    assert await kb_backup.create(owner_db(), KEY, tmp_path, store, NOW, TODAY)
    (path,) = backups(tmp_path)
    assert store.stored == {"weekly/" + path.name: path.read_bytes()}  # noqa: ASYNC240


async def test_the_first_night_of_each_week_goes_to_weekly(tmp_path: Path) -> None:
    store = FakeBackupStore()
    nights = [dt.date(2026, 12, 22), dt.date(2026, 12, 23), dt.date(2026, 12, 28),
              dt.date(2026, 12, 29), dt.date(2027, 1, 2)]
    for i, day in enumerate(nights):
        now = NOW + dt.timedelta(days=i)
        assert await kb_backup.create(owner_db(), KEY, tmp_path, store, now, day)
    folders = [name.split("/")[0] for name in store.stored]
    assert folders == ["weekly", "daily", "weekly", "daily", "daily"]  # 2 Jan: same week


async def test_a_failed_upload_does_not_use_up_the_weeks_copy(tmp_path: Path) -> None:
    failing = FakeBackupStore(fail=StoreError("upload refused (status 503)"))
    assert not await kb_backup.create(owner_db(), KEY, tmp_path, failing, NOW, TODAY)
    store = FakeBackupStore()
    later = NOW + dt.timedelta(days=1)
    assert await kb_backup.create(owner_db(), KEY, tmp_path, store, later, TODAY)
    assert [n.split("/")[0] for n in store.stored] == ["weekly"]  # next good night takes it


async def test_no_upload_link_fails_but_keeps_the_local_copy(tmp_path: Path, capsys) -> None:
    assert not await kb_backup.create(owner_db(), KEY, tmp_path, None, NOW, TODAY)
    assert len(backups(tmp_path)) == 1
    assert "SKIPPED" in capsys.readouterr().out


async def test_a_failed_upload_fails_and_keeps_the_local_copy(tmp_path: Path, capsys) -> None:
    store = FakeBackupStore(fail=StoreError("upload refused (status 403)"))
    assert not await kb_backup.create(owner_db(), KEY, tmp_path, store, NOW, TODAY)
    assert len(backups(tmp_path)) == 1
    assert "upload: FAILED (upload refused (status 403))" in capsys.readouterr().out


def test_the_first_backup_of_a_week_is_kept_longer() -> None:
    assert service.choose_tier(dt.date(2027, 3, 2), {}) == "weekly"  # nothing yet
    done = {"week": "2027-W09"}  # Monday 1 March to Sunday 7 March
    assert service.choose_tier(dt.date(2027, 3, 3), done) == "daily"
    assert service.choose_tier(dt.date(2027, 3, 8), done) == "weekly"  # a new week


def test_a_damaged_note_means_an_extra_weekly_copy_never_a_missing_one(tmp_path: Path) -> None:
    (tmp_path / service.TIERS_FILE).write_text("not json", "utf-8")
    assert service.read_tiers(tmp_path) == {}
    (tmp_path / service.TIERS_FILE).write_text('{"week": 5}', "utf-8")
    assert service.read_tiers(tmp_path) == {}
    service.save_tiers(tmp_path, dt.date(2027, 1, 4))
    assert service.read_tiers(tmp_path) == {"week": "2027-W01"}


def _local(folder: Path, made: dt.datetime, uploaded: bool) -> Path:
    path = folder / f"kb-{made:%Y%m%d-%H%M%S}.dkb"
    path.write_bytes(b"x")
    if uploaded:
        service.mark_uploaded(path)
    return path


def test_only_old_uploaded_copies_leave_the_disk(tmp_path: Path) -> None:
    now = dt.datetime(2027, 1, 31, 20, 0)
    old_up = [_local(tmp_path, now - dt.timedelta(days=d), True) for d in (11, 12)]
    old_not_up = _local(tmp_path, now - dt.timedelta(days=13), False)
    recent = [_local(tmp_path, now - dt.timedelta(days=d), True) for d in (0, 1, 2, 9)]
    other = tmp_path / "notes.dkb"
    other.write_bytes(b"not ours")
    removed = service.prune_local(tmp_path, now)
    assert sorted(removed) == sorted(p.name for p in old_up)
    assert not any(p.exists() for p in old_up)
    assert not any((p.parent / (p.name + service.UPLOADED)).exists() for p in old_up)
    assert old_not_up.exists() and other.exists()  # never uploaded / not a backup name
    assert all(p.exists() for p in recent)


def test_the_newest_copies_stay_even_when_old(tmp_path: Path) -> None:
    now = dt.datetime(2027, 3, 1)
    copies = [_local(tmp_path, now - dt.timedelta(days=30 + d), True) for d in range(4)]
    assert service.prune_local(tmp_path, now) == [copies[3].name]  # 3 newest kept
    assert all(p.exists() for p in copies[:3])


async def test_a_good_night_also_cleans_up_old_local_copies(tmp_path: Path, capsys) -> None:
    old = _local(tmp_path, NOW - dt.timedelta(days=20), True)
    for d in (3, 2, 1):
        _local(tmp_path, NOW - dt.timedelta(days=d), True)
    assert await kb_backup.create(owner_db(), KEY, tmp_path, FakeBackupStore(), NOW, TODAY)
    assert not old.exists()  # noqa: ASYNC240 (test only)
    assert "removed 1 uploaded copies" in capsys.readouterr().out


async def test_a_failed_upload_removes_nothing(tmp_path: Path) -> None:
    old = _local(tmp_path, NOW - dt.timedelta(days=20), True)
    for d in (3, 2, 1):
        _local(tmp_path, NOW - dt.timedelta(days=d), True)
    failing = FakeBackupStore(fail=StoreError("upload refused (status 503)"))
    assert not await kb_backup.create(owner_db(), KEY, tmp_path, failing, NOW, TODAY)
    assert old.exists()  # noqa: ASYNC240 (test only)


async def test_a_failed_backup_emails_its_owner(tmp_path: Path) -> None:
    from app.adapters.fake.mailer import FakeMailer
    from scripts import alerts

    mailer = FakeMailer()
    store = FakeBackupStore(fail=StoreError("upload refused (status 403)"))
    assert not await alerts.run_job("backup", mailer, lambda say: kb_backup.create(
        owner_db(), KEY, tmp_path, store, NOW, TODAY, say))
    [(subject, text)] = mailer.sent
    assert "backup FAILED" in subject and "status 403" in text
