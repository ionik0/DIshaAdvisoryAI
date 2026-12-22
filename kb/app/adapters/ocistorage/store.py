"""Backup upload to Oracle Object Storage through a write-only pre-authenticated request (PAR).

A PAR is a secret URL that Oracle makes for one bucket. Ours only allows writing new objects,
so this needs no Oracle SDK and no account keys, and a stolen server can't read or change
older backups. Only India regions are accepted (client data stays in India, rule 10), and only
the PAR's own host is ever called (rule 29).
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from urllib.parse import quote, urlsplit

import httpx
from pydantic import SecretStr

from app.adapters.http import BACKUP_NAME, read_pieces
from app.core.ports import BackupStore, StoreError

INDIA_HOST = re.compile(
    r"^(?:[a-z0-9-]+\.)?objectstorage\.ap-(?:mumbai|hyderabad)-1"
    r"\.(?:oraclecloud\.com|oci\.customer-oci\.com)$"
)
PAR_PATH = re.compile(r"^/p/[^/]+/n/[^/]+/b/[^/]+/o/$")


def check_par_url(url: str) -> str:
    """The PAR URL if it is an India-region, bucket-level Object Storage PAR; else ValueError."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not INDIA_HOST.match(parts.hostname or ""):
        raise ValueError("KB_BACKUP_PAR_URL must be an https Object Storage URL in Mumbai or "
                         "Hyderabad.")
    if parts.query or parts.fragment or not PAR_PATH.match(parts.path):
        raise ValueError("KB_BACKUP_PAR_URL must be a bucket PAR ending in /o/.")
    return url


class ParStore(BackupStore):
    def __init__(self, par_url: SecretStr, timeout_s: float = 60.0,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base = check_par_url(par_url.get_secret_value())
        self._timeout = httpx.Timeout(timeout_s, connect=10.0)
        self._transport = transport  # tests only; None = the real network

    async def put(self, name: str, path: Path) -> None:
        if not BACKUP_NAME.match(name):
            raise StoreError("Bad backup name.")
        url = self._base + quote(name)
        size = (await asyncio.to_thread(path.stat)).st_size
        async with httpx.AsyncClient(timeout=self._timeout, follow_redirects=False,
                                     transport=self._transport) as client:
            for attempt in (1, 2):  # one retry at most, for network errors and 5xx
                try:
                    response = await client.put(
                        url, content=read_pieces(path),
                        headers={"Content-Length": str(size),
                                 "Content-Type": "application/octet-stream"})
                except httpx.TransportError as exc:
                    if attempt == 2:
                        raise StoreError(f"upload failed ({type(exc).__name__})") from None
                    continue
                if response.status_code < 500 or attempt == 2:
                    break
        if response.status_code != 200:
            raise StoreError(f"upload refused (status {response.status_code})")
