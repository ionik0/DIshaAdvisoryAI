"""KB backups (run from kb/; Slice 7b, ANSWERS 116):

    uv run python scripts/kb_backup.py new-key        # print a new KB_BACKUP_KEY (once)
    uv run python scripts/kb_backup.py create         # nightly: back up, check, upload
    uv run python scripts/kb_backup.py verify FILE    # read a backup back, no database
    uv run python scripts/kb_backup.py restore FILE   # into KB_TEST only, when it is empty

create reads every KB table as the owner (DB_KB_OWNER_*), writes one encrypted file into
KB_BACKUP_DIR, reads it back, and only then uploads it with KB_BACKUP_PAR_URL (Oracle Object
Storage, India). Nothing is ever overwritten. After a good upload, local copies older than 10
days whose upload was confirmed are removed (never the 3 newest; the uploaded copies are never
touched by code). Then a second file with PUBLIC content only (shared pages, figures, sources; no
founder data) goes to Cloudflare R2, when KB_R2_* are set. verify and restore read both kinds.
restore writes only to DB_KB_TEST_USER, whose name must end in _TEST. Exit code 0
when the job worked, 1 otherwise; a failed create also sends an email (Brevo, when set up).
Keep a copy of KB_BACKUP_KEY outside the servers: without it no backup can be read.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import sys
import tempfile
from collections.abc import Awaitable
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KB))

from app.adapters.brevo.client import open_mailer  # noqa: E402
from app.adapters.ocistorage.store import ParStore  # noqa: E402
from app.adapters.oracle.database import open_role  # noqa: E402
from app.adapters.r2.store import open_r2  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.db import DatabaseUnavailableError  # noqa: E402
from app.core.models import india_today  # noqa: E402
from app.core.ports import BackupStore, MailError, ReadDatabase, StoreError  # noqa: E402
from app.features.backup import service  # noqa: E402
from app.features.backup.sealed import new_key  # noqa: E402
from scripts import alerts  # noqa: E402
from scripts.alerts import Say  # noqa: E402

# Our own errors: their text holds no data or secrets, so it may be printed and emailed.
SAFE_ERRORS = (service.BackupError, service.SealError, DatabaseUnavailableError, MailError,
               StoreError)


def _counts(counts: dict[str, int]) -> str:
    return ", ".join(f"{name} {n}" for name, n in counts.items())


async def create(owner: ReadDatabase, key: bytes, folder: Path, store: BackupStore | None,
                 now: dt.datetime, today: dt.date, say: Say = print) -> bool:
    """Back up, read the file back, then upload into its tier folder. True when all worked.
    `now` (UTC) names the file; `today` (India date) picks the folder."""
    result = await service.create_backup(owner, key, folder, now)
    say(f"backup: {result.path.name} ({_counts(result.counts)})")
    if await service.verify_backup(key, result.path) != result.counts:
        say("check: FAILED (the file does not read back the same); not uploaded")
        return False
    say("check: ok")
    if store is None:
        say("upload: SKIPPED (KB_BACKUP_PAR_URL is not set); only the local copy exists")
        return False
    tier = service.choose_tier(today, await asyncio.to_thread(service.read_tiers, folder))
    try:
        await store.put(f"{tier}/{result.path.name}", result.path)
    except StoreError as exc:
        say(f"upload: FAILED ({exc}); the local copy is kept")
        return False
    await asyncio.to_thread(service.save_tiers, folder, today)
    await asyncio.to_thread(service.mark_uploaded, result.path)
    say(f"upload: ok ({tier}/)")
    try:
        removed = await asyncio.to_thread(service.prune_local, folder, now)
    except OSError as exc:
        say(f"local cleanup: FAILED ({type(exc).__name__}); nothing else changed")
        return False
    say(f"local cleanup: removed {len(removed)} uploaded copies older than "
          f"{service.KEEP_LOCAL_DAYS} days" if removed else "local cleanup: nothing to remove")
    return True


async def public_copy(reader: ReadDatabase, key: bytes, folder: Path, store: BackupStore,
                      now: dt.datetime, today: dt.date, say: Say = print) -> bool:
    """Public rows only -> checked -> Cloudflare R2. The file is made in a temporary folder that
    is removed afterwards: the full backup already keeps these rows on this disk."""
    with tempfile.TemporaryDirectory(prefix="public-", dir=folder) as temporary:
        result = await service.create_public_copy(reader, key, Path(temporary), now)
        if await service.verify_backup(key, result.path) != result.counts:
            say("public copy: FAILED (the file does not read back the same); not uploaded")
            return False
        done = await asyncio.to_thread(service.read_tiers, folder, service.PUBLIC_TIERS_FILE)
        tier = service.choose_tier(today, done)
        await store.put(f"{tier}/{result.path.name}", result.path)
    await asyncio.to_thread(service.save_tiers, folder, today, service.PUBLIC_TIERS_FILE)
    say(f"public copy: ok ({tier}/, {_counts(result.counts)})")
    return True


async def step(name: str, work: Awaitable[bool], say: Say) -> bool:
    """One part of the night; its failure is reported and does not stop the next part."""
    try:
        return await work
    except SAFE_ERRORS as exc:
        say(f"{name}: FAILED ({exc})")
    except Exception as exc:  # noqa: BLE001 (the error type only; its text may hold data)
        say(f"{name}: FAILED ({type(exc).__name__})")
    return False


async def main(args: argparse.Namespace) -> int:
    settings = Settings()
    if args.command == "new-key":
        print(new_key())
        return 0
    if args.command == "create":
        ok = await alerts.run_job("backup", open_mailer(settings),
                                  lambda say: nightly(settings, say), SAFE_ERRORS)
        return 0 if ok else 1
    key = service.read_key(settings.kb_backup_key.get_secret_value())
    if args.command == "verify":
        print(f"ok: {_counts(await service.verify_backup(key, Path(args.file)))}")
        return 0
    if args.command == "restore":
        test_db = open_role(settings, "test")
        if test_db is None:
            print("restore needs DB_KB_DSN, DB_KB_TEST_USER and DB_KB_TEST_PASSWORD")
            return 1
        try:
            counts = await service.restore_backup(key, Path(args.file), test_db,
                                                  settings.db_kb_test_user)
        finally:
            await test_db.close()
        print(f"restored into {settings.db_kb_test_user.upper()}: {_counts(counts)}")
        return 0
    raise ValueError("unknown command")


async def nightly(settings: Settings, say: Say) -> bool:
    """The full backup to Oracle, then the public copy to R2. Each runs even if the other fails."""
    key = service.read_key(settings.kb_backup_key.get_secret_value())
    folder = settings.kb_backup_dir
    if folder is None:
        say("create needs KB_BACKUP_DIR")
        return False
    now = dt.datetime.now(dt.UTC).replace(microsecond=0, tzinfo=None)
    today = india_today()
    full = await step("backup", _full(settings, key, folder, now, today, say), say)
    public = await step("public copy", _public(settings, key, folder, now, today, say), say)
    return full and public


async def _full(settings: Settings, key: bytes, folder: Path, now: dt.datetime, today: dt.date,
                say: Say) -> bool:
    par = settings.kb_backup_par_url
    try:
        store = ParStore(par) if par.get_secret_value() else None
    except ValueError as exc:  # our own message; it never holds the link
        say(f"upload: FAILED ({exc})")
        return False
    owner = open_role(settings, "owner")
    if owner is None:
        say("create needs DB_KB_DSN, DB_KB_OWNER_USER and DB_KB_OWNER_PASSWORD")
        return False
    try:
        return await create(owner, key, folder, store, now, today, say)
    finally:
        await owner.close()


async def _public(settings: Settings, key: bytes, folder: Path, now: dt.datetime, today: dt.date,
                  say: Say) -> bool:
    store = open_r2(settings)
    if store is None:
        say("public copy: not set up (KB_R2_* are empty)")
        return True
    reader = open_role(settings, "read")
    if reader is None:
        say("public copy needs DB_KB_READ_USER and DB_KB_READ_PASSWORD")
        return False
    try:
        return await public_copy(reader, key, folder, store, now, today, say)
    finally:
        await reader.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("new-key")
    commands.add_parser("create")
    commands.add_parser("verify").add_argument("file")
    commands.add_parser("restore").add_argument("file")
    try:
        sys.exit(asyncio.run(main(parser.parse_args())))
    except (*SAFE_ERRORS, ValueError) as exc:
        print(f"FAILED: {exc}")  # our own messages; they hold no data or secrets
        sys.exit(1)
