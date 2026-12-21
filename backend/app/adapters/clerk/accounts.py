"""Clerk adapter for the AccountDirectory port: deletes a founder's sign-in account through
Clerk's Backend API (DELETE /v1/users/{user_id}), with httpx.

Used only by the DPDP deletion job (privacy feature). Rule 29: HTTPS only, a time limit on every
call, a capped number of retries on 429, 5xx and network errors, and the reply treated as
untrusted. The user ID is checked against Clerk's ID format before it goes into the URL, so it
can never change the path. The secret key is sent only in the Authorization header.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from app.adapters.clerk.verifier import USER_ID
from app.core.ports import AccountDirectory, AccountDirectoryError

log = logging.getLogger(__name__)

MAX_WAIT_S = 30.0  # never sleep longer than this between retries


class ClerkAccountDirectory(AccountDirectory):
    def __init__(
        self,
        secret_key: str,
        api_url: str,
        timeout_s: float,
        max_retries: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_url.startswith("https://"):
            raise ValueError("The Clerk API URL must start with https://.")
        self._max_retries = max_retries
        self._client = client or httpx.AsyncClient(
            base_url=api_url,
            timeout=timeout_s,
            headers={"Authorization": f"Bearer {secret_key}"},
        )

    async def delete_account(self, user_id: str) -> None:
        if not USER_ID.fullmatch(user_id):
            raise ValueError("Not a Clerk user ID.")
        attempt = 0
        while True:  # ends by returning or raising; at most max_retries + 1 tries
            try:
                response = await self._client.delete(f"/users/{user_id}")
            except httpx.HTTPError as exc:  # timeout, connection refused, ...
                if attempt == self._max_retries:
                    raise AccountDirectoryError("clerk unreachable") from exc
                await asyncio.sleep(min(2.0**attempt, MAX_WAIT_S))
                attempt += 1
                continue
            if response.status_code in (200, 204, 404):  # 404: already gone, which is the goal
                return
            if response.status_code == 429 or response.status_code >= 500:
                log.warning("clerk busy", extra={"status": response.status_code})
                if attempt == self._max_retries:
                    raise AccountDirectoryError(f"clerk {response.status_code}")
                await asyncio.sleep(min(2.0**attempt, MAX_WAIT_S))
                attempt += 1
                continue
            # 401/403 (wrong key) or anything else: retrying won't help.
            raise AccountDirectoryError(f"clerk {response.status_code}")

    async def close(self) -> None:
        await self._client.aclose()
