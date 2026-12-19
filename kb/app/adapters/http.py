"""Shared HTTP call for adapters (rule 29): the caller's client has a timeout and no redirects;
this adds the one capped retry, for network errors and 5xx only, and refuses non-200 answers."""

from __future__ import annotations

from typing import Any

import httpx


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
