"""The public copy on Cloudflare R2: a correct signature, never an overwrite, no key in errors, and
never a founder's row (ANSWERS 127)."""

import hashlib
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.store import FakeBackupStore
from app.adapters.r2.store import R2Store, authorization, open_r2
from app.core.config import Settings
from app.core.ports import StoreError
from app.features.backup import service
from app.features.backup.repository import PUBLIC_TABLES
from scripts import kb_backup
from tests.features.backup.test_service import KEY, NOW, ROWS
from tests.test_backup_script import TODAY

pytestmark = pytest.mark.anyio
ACCOUNT = "0123456789abcdef" * 2
NAME = "daily/kb-public-20261221-203000.dkb"


def test_the_signature_matches_the_published_aws_example() -> None:
    """AWS docs, "Signature Calculations: Transferring Payload in a Single Chunk", GET Object."""
    empty = hashlib.sha256(b"").hexdigest()
    got = authorization(
        "GET", "/test.txt",
        {"host": "examplebucket.s3.amazonaws.com", "range": "bytes=0-9",
         "x-amz-content-sha256": empty, "x-amz-date": "20130524T000000Z"},
        "20130524T000000Z", "us-east-1", "AKIAIOSFODNN7EXAMPLE",
        "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY")
    assert got.endswith(
        "Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41")


def store(handler) -> R2Store:
    return R2Store(ACCOUNT, "kb-public", SecretStr("KEYID"), SecretStr("SECRETKEY"),
                   transport=httpx.MockTransport(handler))


@pytest.fixture
def file(tmp_path: Path) -> Path:
    path = tmp_path / "x.dkb"
    path.write_bytes(b"sealed bytes")
    return path


async def test_the_file_is_put_signed_and_never_overwrites(file: Path) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.read() == b"sealed bytes"
        seen.append(request)
        return httpx.Response(200)

    await store(handler).put(NAME, file)
    [request] = seen
    assert str(request.url) == f"https://{ACCOUNT}.r2.cloudflarestorage.com/kb-public/{NAME}"
    assert request.method == "PUT" and request.headers["if-none-match"] == "*"
    assert request.headers["x-amz-content-sha256"] == hashlib.sha256(b"sealed bytes").hexdigest()
    assert "SECRETKEY" not in str(request.headers)


async def test_a_refused_upload_fails_without_keys(file: Path) -> None:
    for status in (403, 409, 412):  # on a first try, "already there" is a failure too
        with pytest.raises(StoreError) as error:
            await store(lambda r, s=status: httpx.Response(s, text="KEYID")).put(NAME, file)
        assert str(error.value) == f"upload refused (status {status})"
    with pytest.raises(StoreError):
        await store(lambda r: httpx.Response(200)).put("other/x.dkb", file)


async def test_a_lost_answer_is_not_a_failure(file: Path) -> None:
    answers = iter([httpx.Response(503), httpx.Response(412)])
    await store(lambda r: next(answers)).put(NAME, file)
    answers = iter([httpx.Response(503), httpx.Response(503)])
    with pytest.raises(StoreError):
        await store(lambda r: next(answers)).put(NAME, file)


def test_r2_is_set_up_fully_or_not_at_all() -> None:
    def settings(**values: str) -> Settings:
        base = dict.fromkeys(("kb_r2_account_id", "kb_r2_bucket", "kb_r2_access_key_id",
                              "kb_r2_secret_access_key"), "")
        return Settings(_env_file=None, app_env="development", **{**base, **values})

    assert open_r2(settings()) is None
    with pytest.raises(StoreError, match="KB_R2_BUCKET"):
        open_r2(settings(kb_r2_account_id=ACCOUNT))
    with pytest.raises(ValidationError):  # the account ID can't smuggle in another host
        settings(kb_r2_account_id="evil.com/")


def reader(chunks: list[dict]) -> FakeDatabase:
    db = FakeDatabase()
    db.answers.extend([ROWS["kb_sources"], chunks, ROWS["kb_benchmarks"]])
    return db


async def test_only_public_rows_are_copied(tmp_path: Path, capsys) -> None:
    db, r2 = reader(ROWS["kb_chunks"][:1]), FakeBackupStore()
    assert await kb_backup.public_copy(db, KEY, tmp_path, r2, NOW, TODAY)
    [(name, data)] = r2.stored.items()
    assert name == "weekly/kb-public-20261221-203000.dkb"
    sql = " ".join(call.sql for call in db.calls)
    assert "kb_feedback" not in sql and "kb_ingest_log" not in sql
    assert "business_id IS NULL" in PUBLIC_TABLES[1].page
    copy = tmp_path / "copy.dkb"
    copy.write_bytes(data)  # noqa: ASYNC240 (test only)
    counts = await service.verify_backup(KEY, copy)  # the normal verify and restore read it
    assert counts["kb_chunks"] == 1 and counts["kb_feedback"] == 0
    copy.unlink()  # noqa: ASYNC240 (test only)
    left = [path.name for path in tmp_path.iterdir()]  # noqa: ASYNC240 (test only)
    assert left == [service.PUBLIC_TIERS_FILE]  # no second copy stays on the disk


@pytest.mark.parametrize("change", [{"business_id": "biz-1"}, {"collection": "uploads"}])
async def test_a_founders_row_stops_the_public_copy(tmp_path: Path, change: dict) -> None:
    r2 = FakeBackupStore()
    db = reader([{**ROWS["kb_chunks"][0], **change}])
    with pytest.raises(service.BackupError, match="founder"):
        await kb_backup.public_copy(db, KEY, tmp_path, r2, NOW, TODAY)
    assert r2.stored == {}


async def test_one_failed_part_does_not_stop_the_other(tmp_path: Path, monkeypatch, capsys,
                                                       ) -> None:
    async def broken(*args) -> bool:
        raise RuntimeError("row text")

    async def fine(*args) -> bool:
        ran.append(True)
        return True

    ran: list[bool] = []
    settings = Settings(_env_file=None, app_env="development", kb_backup_dir=tmp_path,
                        kb_backup_key=service_key())
    for full, public in ((broken, fine), (fine, broken)):
        monkeypatch.setattr(kb_backup, "_full", full)
        monkeypatch.setattr(kb_backup, "_public", public)
        assert not await kb_backup.nightly(settings, print)
    assert ran == [True, True]
    assert "row text" not in capsys.readouterr().out


def service_key() -> str:
    from app.features.backup.sealed import new_key

    return new_key()
