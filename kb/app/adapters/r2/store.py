"""Upload of the PUBLIC content copy to Cloudflare R2 (ANSWERS 127). Founder data never goes here.

R2 speaks the S3 protocol, so each request is signed with AWS Signature V4 (written out below;
no package needed). The host is built from the account ID, so only Cloudflare is ever called.
R2 has no write-only key: the bucket lock (set in the dashboard) protects older copies.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import hmac
from collections.abc import Mapping
from pathlib import Path

import httpx
from pydantic import SecretStr

from app.adapters.http import BACKUP_NAME, read_pieces
from app.core.config import Settings
from app.core.ports import BackupStore, StoreError

REGION = "auto"  # R2's only region name
SERVICE = "s3"


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def authorization(method: str, path: str, headers: Mapping[str, str], now: str, region: str,
                  key_id: str, secret: str) -> str:
    """The Signature V4 `Authorization` header. `headers` has lower-case names and holds every
    signed header, `x-amz-content-sha256` included; `now` looks like 20261222T210000Z."""
    names = ";".join(sorted(headers))
    lines = "".join(f"{name}:{headers[name].strip()}\n" for name in sorted(headers))
    request = "\n".join([method, path, "", lines, names, headers["x-amz-content-sha256"]])
    scope = f"{now[:8]}/{region}/{SERVICE}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", now, scope,
                         hashlib.sha256(request.encode()).hexdigest()])
    key = f"AWS4{secret}".encode()
    for part in (now[:8], region, SERVICE, "aws4_request"):
        key = _hmac(key, part)
    signature = _hmac(key, to_sign).hex()
    return (f"AWS4-HMAC-SHA256 Credential={key_id}/{scope},SignedHeaders={names},"
            f"Signature={signature}")


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class R2Store(BackupStore):
    def __init__(self, account_id: str, bucket: str, key_id: SecretStr, secret: SecretStr,
                 timeout_s: float = 60.0,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._host = f"{account_id}.r2.cloudflarestorage.com"
        self._bucket = bucket
        self._key_id, self._secret = key_id, secret
        self._timeout = httpx.Timeout(timeout_s, connect=10.0)
        self._transport = transport  # tests only; None = the real network

    async def put(self, name: str, path: Path) -> None:
        if not BACKUP_NAME.match(name):
            raise StoreError("Bad backup name.")
        target = f"/{self._bucket}/{name}"  # only a-z, 0-9, - . / so nothing needs escaping
        digest = await asyncio.to_thread(_sha256, path)
        size = (await asyncio.to_thread(path.stat)).st_size
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=False,
                                     transport=self._transport) as client:
            for attempt in (1, 2):  # one retry at most, for network errors and 5xx
                now = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%SZ")
                headers = {"host": self._host, "x-amz-content-sha256": digest,
                           "x-amz-date": now, "if-none-match": "*"}  # never overwrite (Rule 0)
                headers["authorization"] = authorization(
                    "PUT", target, headers, now, REGION, self._key_id.get_secret_value(),
                    self._secret.get_secret_value())
                headers["content-length"] = str(size)
                try:
                    response = await client.put(f"https://{self._host}{target}",
                                                content=read_pieces(path), headers=headers)
                except httpx.TransportError as exc:
                    if attempt == 2:
                        raise StoreError(f"upload failed ({type(exc).__name__})") from None
                    continue
                if response.status_code < 500 or attempt == 2:
                    break
        # On a retry, "already there" (412, or 409 from the bucket lock) means the first try was
        # stored and only its answer got lost.
        if attempt == 2 and response.status_code in (409, 412):
            return
        if response.status_code != 200:
            raise StoreError(f"upload refused (status {response.status_code})")


def open_r2(settings: Settings) -> R2Store | None:
    """None when R2 is not set up. A half-filled setup is an error, so it is noticed at once."""
    key_id, secret = settings.kb_r2_access_key_id, settings.kb_r2_secret_access_key
    filled = [bool(value) for value in (settings.kb_r2_account_id, settings.kb_r2_bucket,
                                        key_id.get_secret_value(), secret.get_secret_value())]
    if not any(filled):
        return None
    if not all(filled):
        raise StoreError("set all of KB_R2_ACCOUNT_ID, KB_R2_BUCKET, KB_R2_ACCESS_KEY_ID and "
                         "KB_R2_SECRET_ACCESS_KEY")
    return R2Store(settings.kb_r2_account_id, settings.kb_r2_bucket, key_id, secret)
