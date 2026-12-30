"""Backup, read-back and restore with the fake database (Slice 7b, ANSWERS 116)."""

import datetime as dt
import re
from pathlib import Path

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.ports import EMBEDDING_DIMS
from app.features.backup import repository, service
from app.features.backup.repository import TABLES
from app.features.backup.sealed import SealError, new_key, read_key

pytestmark = pytest.mark.anyio

KEY = read_key(new_key())
NOW = dt.datetime(2026, 12, 21, 20, 30, 0)
T = dt.datetime(2026, 12, 1, 9, 15, 0, 123000)
VECTOR = [i / EMBEDDING_DIMS for i in range(EMBEDDING_DIMS)]

ROWS = {
    "kb_sources": [{"source_id": "disha", "name": "Disha", "url": "https://x.in", "licence": "own",
                    "terms_checked_on": T, "reviewer": "r", "tag_type": "general",
                    "refresh": "manual", "last_refreshed": None}],
    "kb_chunks": [{"chunk_id": f"c{i}", "source_id": "disha", "batch_id": "b1",
                   "collection": "uploads" if i else "playbooks", "title": "₹ price हिंदी",
                   "text": "line one\nline \"two\"", "embedding": VECTOR, "industries": None,
                   "plans": None, "agent_roles": None, "country": "IN", "city": None,
                   "business_id": "biz-1" if i else None, "published_on": T, "valid_until": None,
                   "status": "approved", "created_at": T, "hidden_at": None,
                   "content_key": None if i else "faq/a",
                   "embed_model": "bge-m3@a206e10e995a"} for i in range(3)],
    "kb_benchmarks": [{"benchmark_id": "gdp", "source_id": "disha", "batch_id": "b2",
                       "industry": "all", "metric": "gdp", "value": "6.5", "unit": "%",
                       "year": 2025, "geography": "IN", "indicative": 0, "published_on": T,
                       "valid_until": T, "status": "approved"}],
    "kb_ingest_log": [{"log_id": 7, "batch_id": "b1", "action": "approve", "chunk_count": 3,
                       "benchmark_count": 0, "actor": "r", "at": T, "content_key": None}],
    "kb_feedback": [{"feedback_id": "f1", "chunk_id": "c0", "business_id": "biz-1",
                     "verdict": "wrong", "note": "old figure", "at": T}],
    "kb_feedback_totals": [{"chunk_id": "c0", "helpful": 0, "wrong": 1, "updated_at": T}],
}
COUNTS = {name: len(rows) for name, rows in ROWS.items()}


def owner_db() -> FakeDatabase:
    db = FakeDatabase()
    db.answers.extend(ROWS[table.name] for table in TABLES)
    return db


async def make(tmp_path: Path) -> Path:
    result = await service.create_backup(owner_db(), KEY, tmp_path, NOW)
    assert result.counts == COUNTS
    return result.path


async def test_a_backup_reads_back_with_every_row(tmp_path: Path) -> None:
    path = await make(tmp_path)
    assert path.name == "kb-20261221-203000.dkb"
    assert list(tmp_path.iterdir()) == [path]  # noqa: ASYNC240 (test: .part became the backup)
    assert await service.verify_backup(KEY, path) == COUNTS
    raw = path.read_bytes()
    assert b"biz-1" not in raw and b"old figure" not in raw  # encrypted


async def test_every_value_comes_back_exactly(tmp_path: Path) -> None:
    path = await make(tmp_path)
    got = {table.name: rows for table, rows in service._batches(KEY, path)}
    chunk = got["kb_chunks"][0]
    assert list(chunk["v_embedding"]) == pytest.approx(VECTOR)  # float32 precision
    assert chunk["v_title"] == "₹ price हिंदी" and chunk["v_text"] == "line one\nline \"two\""
    assert chunk["v_created_at"] == T and chunk["v_hidden_at"] is None
    assert "v_log_id" not in got["kb_ingest_log"][0]  # the database numbers log rows again


async def test_large_tables_are_read_page_by_page(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(service, "MAX_ROWS", 2)
    db = FakeDatabase()
    chunks = ROWS["kb_chunks"]
    db.answers.extend([ROWS["kb_sources"], chunks[:2], chunks[2:], *[
        ROWS[t.name] for t in TABLES[2:]]])
    result = await service.create_backup(db, KEY, tmp_path, NOW)
    assert result.counts["kb_chunks"] == 3
    pages = [c.params for c in db.calls if c.sql == repository.CHUNKS.page]
    assert pages == [{"after": None, "limit": 2}, {"after": "c1", "limit": 2}]


async def test_a_backup_never_overwrites_a_file(tmp_path: Path) -> None:
    path = await make(tmp_path)
    before = path.read_bytes()
    with pytest.raises(service.BackupError, match="never overwrites"):
        await service.create_backup(owner_db(), KEY, tmp_path, NOW)
    assert path.read_bytes() == before


async def test_a_failed_backup_removes_only_its_own_unfinished_file(tmp_path: Path) -> None:
    older = await make(tmp_path)
    other = tmp_path / "kb-20261220-203000.dkb.part"
    other.write_bytes(b"not made by this run")  # noqa: ASYNC240 (test only)
    db = FakeDatabase()
    db.answers.extend([ROWS["kb_sources"], RuntimeError("connection lost")])
    with pytest.raises(RuntimeError):
        await service.create_backup(db, KEY, tmp_path, NOW + dt.timedelta(days=1))
    assert sorted(tmp_path.iterdir()) == sorted([older, other])  # noqa: ASYNC240 (test only)
    assert await service.verify_backup(KEY, older) == COUNTS


async def test_a_new_column_type_stops_the_backup(tmp_path: Path) -> None:
    db = FakeDatabase()
    db.answers.append([{**ROWS["kb_sources"][0], "name": b"bytes"}])
    with pytest.raises(service.BackupError, match="kb_sources.name"):
        await service.create_backup(db, KEY, tmp_path, NOW)


def counts_answers(n: int) -> list[dict]:
    return [{"n": n} for _ in TABLES]


async def test_restore_fills_an_empty_test_schema_in_order(tmp_path: Path) -> None:
    path = await make(tmp_path)
    db = FakeDatabase()
    db.answers.extend(counts_answers(0))
    db.answers.extend(COUNTS[t.name] for t in TABLES)  # one execute_many per table
    db.answers.extend({"n": COUNTS[t.name]} for t in TABLES)
    assert await service.restore_backup(KEY, path, db, "kb_test") == COUNTS
    inserts = [c for c in db.calls if c.method == "execute_many"]
    assert [c.sql for c in inserts] == [t.insert for t in TABLES]  # sources first
    assert inserts[1].params[1]["v_business_id"] == "biz-1"


async def test_restore_refuses_any_schema_but_a_test_one(tmp_path: Path) -> None:
    path = await make(tmp_path)
    for schema in ("KB_OWNER", "KB", "KB_TEST_REAL", "TEST", "kb_testx"):
        db = FakeDatabase()
        with pytest.raises(service.BackupError, match="_TEST"):
            await service.restore_backup(KEY, path, db, schema)
        assert db.calls == []  # not even a read


async def test_restore_never_writes_over_rows(tmp_path: Path) -> None:
    path = await make(tmp_path)
    db = FakeDatabase()
    db.answers.extend([{"n": 0}, {"n": 4}])
    with pytest.raises(service.BackupError, match="not empty"):
        await service.restore_backup(KEY, path, db, "KB_TEST")
    assert not any(c.method == "execute_many" for c in db.calls)


async def test_a_changed_backup_restores_nothing(tmp_path: Path) -> None:
    path = await make(tmp_path)
    raw = bytearray(path.read_bytes())
    raw[-5] ^= 1
    path.write_bytes(bytes(raw))
    db = FakeDatabase()
    with pytest.raises(SealError):
        await service.restore_backup(KEY, path, db, "KB_TEST")
    assert db.calls == []  # the whole file is checked before the first write


async def test_wrong_row_counts_after_a_restore_are_reported(tmp_path: Path) -> None:
    path = await make(tmp_path)
    db = FakeDatabase()
    db.answers.extend(counts_answers(0))
    db.answers.extend(COUNTS[t.name] for t in TABLES)
    db.answers.append({"n": 0})  # kb_sources came out empty
    with pytest.raises(service.BackupError, match="wrong number"):
        await service.restore_backup(KEY, path, db, "KB_TEST")


def _migration_columns() -> dict[str, set[str]]:
    """Every column each table has after all migrations, read from the migration files."""
    text = "\n".join(p.read_text("utf-8") for p in
                     sorted(Path("migrations/versions").glob("*.py")))
    columns: dict[str, set[str]] = {}
    for table, body in re.findall(r"CREATE TABLE (\w+) \((.*?)\n    \)", text, re.S):
        names = {line.split()[0] for line in body.strip().splitlines()}
        columns[table] = {n for n in names if n.isidentifier() and n.upper() != "PRIMARY"}
        if "{_STATUS}" in body:
            columns[table].add("status")
    for table, column in re.findall(r"ALTER TABLE (\w+) ADD \((\w+)", text):
        columns[table].add(column)
    return columns


def test_the_backup_covers_every_table_and_column() -> None:
    expected = _migration_columns()
    assert {t.name for t in TABLES} == set(expected)  # a new table must join the backup
    for table in TABLES:
        assert set(table.columns) == expected[table.name], table.name
        for column in table.columns:  # every column is read, and written back unless made
            assert column in table.page
            assert column in table.not_inserted or f":v_{column}" in table.insert
