"""The backup upload: India-region PAR links only, the secret URL never in an error."""

from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.adapters.ocistorage.store import ParStore, check_par_url
from app.core.ports import StoreError

pytestmark = pytest.mark.anyio

PAR = "https://objectstorage.ap-mumbai-1.oraclecloud.com/p/SECRETTOKEN/n/ns/b/kb-backups/o/"


@pytest.mark.parametrize("url", [
    PAR,
    "https://objectstorage.ap-hyderabad-1.oraclecloud.com/p/t/n/ns/b/b/o/",
    "https://ns.objectstorage.ap-mumbai-1.oci.customer-oci.com/p/t/n/ns/b/b/o/",
])
def test_india_par_links_are_accepted(url: str) -> None:
    assert check_par_url(url) == url


@pytest.mark.parametrize("url", [
    "http://objectstorage.ap-mumbai-1.oraclecloud.com/p/t/n/ns/b/b/o/",  # not https
    "https://objectstorage.us-ashburn-1.oraclecloud.com/p/t/n/ns/b/b/o/",  # outside India
    "https://objectstorage.ap-mumbai-1.oraclecloud.com.evil.com/p/t/n/ns/b/b/o/",
    "https://objectstorage.ap-mumbai-1.oraclecloud.com/n/ns/b/b/o/",  # not a PAR
    "https://objectstorage.ap-mumbai-1.oraclecloud.com/p/t/n/ns/b/b/o/file",  # one object
    "https://objectstorage.ap-mumbai-1.oraclecloud.com/p/t/n/ns/b/b/o/?x=1",
    "https://s3.amazonaws.com/bucket/",
])
def test_other_links_are_refused(url: str) -> None:
    with pytest.raises(ValueError):
        check_par_url(url)


def store(handler) -> ParStore:
    return ParStore(SecretStr(PAR), transport=httpx.MockTransport(handler))


async def test_the_file_is_put_under_its_name(tmp_path: Path) -> None:
    path = tmp_path / "kb-20261221-203000.dkb"
    path.write_bytes(b"sealed bytes")  # noqa: ASYNC240 (test setup)
    name = "weekly/" + path.name
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), request.read()))
        return httpx.Response(200)

    await store(handler).put(name, path)
    assert seen == [("PUT", PAR + name, b"sealed bytes")]


async def test_a_refused_upload_fails_without_the_secret_url(tmp_path: Path) -> None:
    path = tmp_path / "kb-1.dkb"
    path.write_bytes(b"x")  # noqa: ASYNC240 (test setup)
    with pytest.raises(StoreError) as error:
        await store(lambda r: httpx.Response(403)).put("daily/kb-1.dkb", path)
    assert "403" in str(error.value) and "SECRETTOKEN" not in str(error.value)


async def test_one_retry_after_a_server_error(tmp_path: Path) -> None:
    path = tmp_path / "kb-1.dkb"
    path.write_bytes(b"x")  # noqa: ASYNC240 (test setup)
    answers = iter([httpx.Response(503), httpx.Response(200)])
    await store(lambda r: next(answers)).put("daily/kb-1.dkb", path)
    answers = iter([httpx.Response(503), httpx.Response(503), httpx.Response(200)])
    with pytest.raises(StoreError):
        await store(lambda r: next(answers)).put("daily/kb-1.dkb", path)


async def test_only_backup_names_are_uploaded(tmp_path: Path) -> None:
    with pytest.raises(StoreError):
        await store(lambda r: httpx.Response(200)).put("../other", tmp_path / "x")
    with pytest.raises(StoreError):  # a backup always goes into daily/ or weekly/
        await store(lambda r: httpx.Response(200)).put("kb-1.dkb", tmp_path / "x")
