"""The KB's nightly backup, its check, and restore into KB_TEST only (Slice 7b, ANSWERS 116).

create_backup: every KB table, read as the owner, as gzip-compressed JSON lines, encrypted
  (sealed.py) into a new file. Nothing is ever overwritten; a failed run removes only its own
  unfinished file.
verify_backup: reads a file back without a database: right key, nothing changed or cut short,
  and the row counts at its end match. A backup is uploaded only after it passes.
restore_backup: verify first, then copy the rows into a *_TEST schema whose tables are empty.
  It refuses any other target and never overwrites (Rule 0).
Disk and CPU work runs in a thread, a page at a time, so the event loop is never blocked.
"""

from __future__ import annotations

import array
import asyncio
import base64
import datetime as dt
import json
import re
import sys
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.db import MAX_ROWS
from app.core.ports import EMBEDDING_DIMS, ReadDatabase, Row, WriteDatabase
from app.features.backup import repository
from app.features.backup.repository import PUBLIC_TABLES, TABLES, Table
from app.features.backup.sealed import Sealer, SealError, read_key, unseal

__all__ = ["BackupError", "BackupResult", "SealError", "choose_tier", "create_backup",
           "create_public_copy", "last_upload", "mark_uploaded", "prune_local", "read_key",
           "read_tiers", "restore_backup", "save_tiers", "verify_backup"]

FORMAT = "disha-kb-backup"
VERSION = 1
INSERT_BATCH = 500  # rows per execute_many round trip
TEST_SCHEMA = re.compile(r"^[A-Z][A-Z0-9_]*_TEST$")
NAME = "kb-{:%Y%m%d-%H%M%S}.dkb"
PUBLIC_NAME = "kb-public-{:%Y%m%d-%H%M%S}.dkb"


class BackupError(Exception):
    """A backup or restore was refused or failed. The message holds no row data."""


@dataclass(frozen=True)
class BackupResult:
    path: Path
    counts: dict[str, int]


# --- which folder a backup goes in (ANSWERS 119, 120) -------------------------------------------
# Nothing is kept longer than 30 days (user, ANSWERS 120). The bucket's lifecycle rules (set in the
# Oracle console) remove weekly/ files after 30 days and daily/ files sooner.
TIERS_FILE = "tiers.json"  # in KB_BACKUP_DIR: the week that already has a copy
PUBLIC_TIERS_FILE = "tiers-public.json"  # the same for the public copy on R2


def _week(day: dt.date) -> str:
    year, week, _ = day.isocalendar()
    return f"{year}-W{week:02d}"


def choose_tier(today: dt.date, done: dict[str, str]) -> str:
    """The first good backup of a week (Monday to Sunday) goes to weekly/, the rest to daily/.
    Going by what was uploaded, not by the weekday, means a failed Monday still leaves that
    week a copy. `today` is the India date."""
    return "weekly" if done.get("week") != _week(today) else "daily"


def read_tiers(folder: Path, name: str = TIERS_FILE) -> dict[str, str]:
    """What was uploaded so far. A missing or damaged note means none, which can only cause an
    extra weekly copy, never a missing one."""
    try:
        data = json.loads((folder / name).read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("week"), str):
        return {}
    return {"week": data["week"]}


def save_tiers(folder: Path, today: dt.date, name: str = TIERS_FILE) -> None:
    """Called only after an upload worked."""
    note = folder / name
    new = note.with_name(name + ".new")
    new.write_text(json.dumps({"week": _week(today)}), "utf-8")
    new.replace(note)  # this small note is the only file the backup ever replaces


# --- local copies on the server's disk (ANSWERS 120) ----------------------------------------
# The user approved this one deleting path (Rule 0): a local copy is removed only when it is
# older than KEEP_LOCAL_DAYS, its upload was confirmed, and it is not among the newest few.
# The copies in Object Storage are never touched by code.
KEEP_LOCAL_DAYS = 10
KEEP_NEWEST = 3  # kept even if old, e.g. when backups stopped for a while
UPLOADED = ".uploaded"  # an empty marker file written only after an upload worked
LOCAL_NAME = re.compile(r"^kb-(\d{8}-\d{6})\.dkb$")


def mark_uploaded(path: Path) -> None:
    path.with_name(path.name + UPLOADED).touch(exist_ok=False)


def last_upload(folder: Path) -> dt.datetime | None:
    """When (UTC) the newest backup with a confirmed upload was made; None if there is none."""
    made = [dt.datetime.strptime(match.group(1), "%Y%m%d-%H%M%S")
            for path in folder.glob("*" + UPLOADED)
            if (match := LOCAL_NAME.match(path.name.removesuffix(UPLOADED)))]
    return max(made, default=None)


def prune_local(folder: Path, now: dt.datetime) -> list[str]:
    """Removes old local copies that are safely uploaded; returns their names."""
    copies: list[tuple[dt.datetime, Path]] = []
    for path in folder.iterdir():
        match = LOCAL_NAME.match(path.name)
        if match and path.is_file() and not path.is_symlink():
            copies.append((dt.datetime.strptime(match.group(1), "%Y%m%d-%H%M%S"), path))
    copies.sort(reverse=True)  # newest first
    cutoff = now - dt.timedelta(days=KEEP_LOCAL_DAYS)
    removed: list[str] = []
    for made, path in copies[KEEP_NEWEST:]:
        marker = path.with_name(path.name + UPLOADED)
        if made < cutoff and marker.is_file():
            path.unlink()
            marker.unlink()
            removed.append(path.name)
    return removed


# --- values to JSON and back -------------------------------------------------------------------

def _vector_bytes(value: Any) -> bytes:
    vector = array.array("f", value)
    if len(vector) != EMBEDDING_DIMS:
        raise BackupError("A stored vector has the wrong size.")
    if sys.byteorder != "little":  # the file always holds little-endian floats
        vector.byteswap()
    return vector.tobytes()


def _encode(table: Table, row: Row) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for column in table.columns:
        value = row[column]
        if value is None or isinstance(value, (str, int, float)) and not isinstance(value, bool):
            out[column] = value
        elif column in table.vectors:
            out[column] = base64.b64encode(_vector_bytes(value)).decode()
        elif column in table.times and isinstance(value, dt.datetime):
            out[column] = value.isoformat()
        else:  # a new column type: stop, so a backup is never silently incomplete
            raise BackupError(f"{table.name}.{column} has a type the backup can't store.")
    return out


def _decode(table: Table, row: dict[str, Any]) -> dict[str, Any]:
    if set(row) != set(table.columns):
        raise BackupError(f"A {table.name} row has the wrong columns.")
    out: dict[str, Any] = {}
    for column in table.columns:
        if column in table.not_inserted:
            continue
        value = row[column]
        if value is not None and column in table.vectors:
            vector = array.array("f", base64.b64decode(value))
            if sys.byteorder != "little":
                vector.byteswap()
            if len(vector) != EMBEDDING_DIMS:
                raise BackupError("A stored vector has the wrong size.")
            value = vector
        elif value is not None and column in table.times:
            value = dt.datetime.fromisoformat(value)
        out[f"v_{column}"] = value
    return out


# --- create ------------------------------------------------------------------------------------

class _Writer:
    """JSON lines -> gzip -> encryption -> the file. Used from one thread at a time."""

    def __init__(self, key: bytes, path: Path) -> None:
        self._path = path
        self._file = path.open("xb")  # x: never overwrite an existing file (Rule 0)
        self._sealer = Sealer(key, self._file)
        self._gzip = zlib.compressobj(6, zlib.DEFLATED, 31)

    def records(self, records: list[dict[str, Any]]) -> None:
        text = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
                       for r in records)
        self._sealer.write(self._gzip.compress(text.encode("utf-8")))

    def finish(self) -> None:
        self._sealer.write(self._gzip.flush())
        self._sealer.close()
        self._file.flush()
        self._file.close()

    def abandon(self) -> None:
        """Closes and removes this run's own unfinished file (user, ANSWERS 128). It was created
        by this run (mode x) and can't be read back, so no backup is ever lost here."""
        self._file.close()
        self._path.unlink(missing_ok=True)


async def create_backup(owner: ReadDatabase, key: bytes, folder: Path,
                        now: dt.datetime) -> BackupResult:
    """Writes a new backup file in `folder` and returns it with its row counts. A failed run
    removes its own unfinished `.part` file and nothing else, so failures can't fill the disk."""
    return await _write(owner, key, folder / NAME.format(now), now, TABLES)


async def create_public_copy(reader: ReadDatabase, key: bytes, folder: Path,
                             now: dt.datetime) -> BackupResult:
    """The same file format with public rows only, for storage outside India. Three locks keep
    founder data out: `reader` is the read role, to which the database shows public rows only;
    the SQL asks for public rows only; and _encode_public refuses any other row."""
    return await _write(reader, key, folder / PUBLIC_NAME.format(now), now, PUBLIC_TABLES,
                        public=True)


def _encode_public(table: Table, row: Row) -> dict[str, Any]:
    if row.get("business_id") is not None or row.get("collection") == "uploads":
        raise BackupError("A founder's row reached the public copy; nothing was uploaded.")
    return _encode(table, row)


async def _write(db: ReadDatabase, key: bytes, final: Path, now: dt.datetime,
                 tables: tuple[Table, ...], public: bool = False) -> BackupResult:
    encode = _encode_public if public else _encode
    part = final.with_name(final.name + ".part")
    if await asyncio.to_thread(final.exists):
        raise BackupError(f"{final.name} already exists; a backup never overwrites one.")
    writer = await asyncio.to_thread(_Writer, key, part)
    counts = {table.name: 0 for table in TABLES}  # a table left out counts as empty
    try:
        await asyncio.to_thread(writer.records, [{"format": FORMAT, "version": VERSION,
                                                  "created_at": now.isoformat()}])
        for table in tables:
            params = table.start()
            while True:
                rows = await db.fetch_all(table.page, params, limit=MAX_ROWS)
                records = [{"t": table.name, "r": encode(table, row)} for row in rows]
                await asyncio.to_thread(writer.records, records)
                counts[table.name] += len(rows)
                if len(rows) < MAX_ROWS:
                    break
                params = table.after(rows[-1])
        await asyncio.to_thread(writer.records, [{"end": counts}])
        await asyncio.to_thread(writer.finish)
    except BaseException:
        await asyncio.to_thread(writer.abandon)
        raise
    await asyncio.to_thread(part.rename, final)
    return BackupResult(final, counts)


# --- read back ---------------------------------------------------------------------------------

def _records(key: bytes, path: Path) -> Iterator[dict[str, Any]]:
    """Every JSON record in the file, in order. Raises SealError or BackupError."""
    gunzip = zlib.decompressobj(31)
    rest = b""
    with path.open("rb") as file:
        for plain in unseal(key, file):
            try:
                rest += gunzip.decompress(plain)
            except zlib.error:
                raise BackupError("The backup file is damaged.") from None
            *lines, rest = rest.split(b"\n")
            for line in lines:
                yield json.loads(line)
    if rest or not gunzip.eof:
        raise BackupError("The backup file is damaged.")


def _batches(key: bytes, path: Path) -> Iterator[tuple[Table, list[dict[str, Any]]]]:
    """(table, up to INSERT_BATCH decoded rows), checking the file's shape as it goes: the
    header first, tables in restore order, and an end record whose counts match."""
    records = _records(key, path)
    header = next(records, None)
    if not header or header.get("format") != FORMAT or header.get("version") != VERSION:
        raise BackupError("This file is not a KB backup this code can read.")
    counts = {table.name: 0 for table in TABLES}
    order = {table.name: i for i, table in enumerate(TABLES)}
    place = 0
    batch: list[dict[str, Any]] = []
    table = TABLES[0]
    for record in records:
        if "end" in record:
            if batch:
                yield table, batch
            if record["end"] != counts:
                raise BackupError("The row counts at the end of the backup don't match.")
            if next(records, None) is not None:
                raise BackupError("The backup file has records after its end.")
            return
        name = record.get("t")
        if name not in order or order[name] < place:
            raise BackupError("The backup file's tables are out of order.")
        if order[name] > place or len(batch) == INSERT_BATCH:
            if batch:
                yield table, batch
            batch = []
            place = order[name]
            table = repository.BY_NAME[name]
        batch.append(_decode(table, record["r"]))
        counts[name] += 1
    raise BackupError("The backup file is cut short.")


def _next_batch(batches: Iterator[tuple[Table, list[dict[str, Any]]]],
                ) -> tuple[Table, list[dict[str, Any]]] | None:
    return next(batches, None)


async def verify_backup(key: bytes, path: Path) -> dict[str, int]:
    """Reads the whole file; returns rows per table. Raises SealError or BackupError."""
    def count() -> dict[str, int]:
        counts = {table.name: 0 for table in TABLES}
        for table, rows in _batches(key, path):
            counts[table.name] += len(rows)
        return counts
    return await asyncio.to_thread(count)


# --- restore -----------------------------------------------------------------------------------

async def restore_backup(key: bytes, path: Path, test_db: WriteDatabase,
                         test_schema: str) -> dict[str, int]:
    """Copies a verified backup into an empty *_TEST schema; returns rows per table."""
    if not TEST_SCHEMA.match(test_schema.upper()):
        raise BackupError("A restore writes only to a schema whose name ends in _TEST.")
    expected = await verify_backup(key, path)  # whole file checked before the first write
    for table in TABLES:
        row = await test_db.fetch_one(table.count, {})
        if row is None or row["n"] != 0:
            raise BackupError(f"{table.name} in {test_schema.upper()} is not empty; a restore "
                              "never overwrites. Empty the test schema first.")
    batches = _batches(key, path)
    while (step := await asyncio.to_thread(_next_batch, batches)) is not None:
        table, rows = step
        await test_db.execute_many(table.insert, rows)
    for table in TABLES:
        row = await test_db.fetch_one(table.count, {})
        if row is None or row["n"] != expected[table.name]:
            raise BackupError(f"{table.name} in {test_schema.upper()} has the wrong number of "
                              "rows after the restore.")
    return expected
