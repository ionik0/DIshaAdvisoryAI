"""Shared HTTP call for adapters (rule 29): the caller's client has a timeout and no redirects;
this adds the one capped retry, for network errors and 5xx only, and refuses non-200 answers."""

from __future__ import annotations

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx

BACKUP_NAME = re.compile(r"^(?:daily|weekly)/[a-z0-9-]{1,80}\.dkb$")  # both backup stores
PIECE = 1024 * 1024  # bytes read from disk at a time


class HttpError(Exception):
    """The service did not answer with 200. The message holds no URL, key or body."""


async def send(client: httpx.AsyncClient, method: str, url: str, **kwargs: Any) -> httpx.Response:
    for attempt in (1, 2):  # one retry at most
        try:
            response = await client.request(method, url, **kwargs)
        except httpx.TransportError as exc:
            if attempt == 2:
                raise HttpError(exc.__class__.__name__) from exc
            continue
        if response.status_code < 500 or attempt == 2:
            break
    if response.status_code != 200:
        raise HttpError(f"status {response.status_code}")
    return response


async def read_pieces(path: Path) -> AsyncIterator[bytes]:
    """The file in pieces, so a large backup is never held in memory. Disk reads run in a
    thread, so the event loop is never blocked (rule 37)."""
    with path.open("rb") as file:
        while piece := await asyncio.to_thread(file.read, PIECE):
            yield piece
