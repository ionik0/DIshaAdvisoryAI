"""Clerk adapter for the AccountDirectory port, through Clerk's Backend API with httpx:
- delete_account (DELETE /v1/users/{user_id}): the DPDP deletion job (privacy feature) only.
- find_accounts and get_accounts (GET /v1/users): the admin dashboard, to show and search the
  founders' names and emails, which are kept only in Clerk (ANSWERS 125).

Rule 29: HTTPS only, a time limit on every call, a capped number of retries on 429, 5xx and
network errors, and the reply treated as untrusted (shape checked, text cleaned and cut). The
user ID is checked against Clerk's ID format before it goes into the URL, so it can never change
the path. Search text goes only in the query string, encoded by httpx. The secret key is sent only
in the Authorization header.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

import httpx

from app.adapters.clerk.verifier import USER_ID
from app.core.ports import Account, AccountDirectory, AccountDirectoryError

log = logging.getLogger(__name__)

MAX_WAIT_S = 30.0  # never sleep longer than this between retries
MAX_IDS = 100  # Clerk's limit for user_id filters
MAX_NAME_CHARS = 200
MAX_EMAIL_CHARS = 320


def _text(value: object, max_chars: int) -> str | None:
    """A string from Clerk with characters that don't print removed and cut to a length."""
    if not isinstance(value, str):
        return None
    cleaned = "".join(ch for ch in value if ch.isprintable()).strip()
    return cleaned[:max_chars] or None


def _primary_email(item: dict[str, object]) -> str | None:
    emails = item.get("email_addresses")
    if not isinstance(emails, list):
        return None
    primary_id = item.get("primary_email_address_id")
    first: str | None = None
    for entry in emails:
        if not isinstance(entry, dict):
            continue
        address = _text(entry.get("email_address"), MAX_EMAIL_CHARS)
        if address is None:
            continue
        if entry.get("id") == primary_id:
            return address
        first = first or address
    return first


def _signed_up_at(value: object) -> datetime | None:
    """Clerk sends Unix time in milliseconds."""
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return None
    try:
        return datetime.fromtimestamp(value / 1000, UTC)
    except (OverflowError, OSError, ValueError):
        return None


def _account(item: object) -> Account | None:
    """One user object from Clerk, or None if it doesn't look like one."""
    if not isinstance(item, dict):
        return None
    user_id = item.get("id")
    if not isinstance(user_id, str) or not USER_ID.fullmatch(user_id):
        return None
    parts = [_text(item.get("first_name"), 100), _text(item.get("last_name"), 100)]
    name = " ".join(part for part in parts if part) or None
    return Account(
        user_id=user_id,
        name=name,
        email=_primary_email(item),
        signed_up_at=_signed_up_at(item.get("created_at")),
    )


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

    async def find_accounts(self, query: str | None, limit: int, offset: int) -> list[Account]:
        params: list[tuple[str, str | int]] = [
            ("limit", limit), ("offset", offset), ("order_by", "-created_at"),
        ]
        if query:
            params.append(("query", query))
        return await self._list(params, limit)

    async def get_accounts(self, user_ids: list[str]) -> list[Account]:
        if not user_ids:
            return []
        if len(user_ids) > MAX_IDS:
            raise ValueError("At most 100 user IDs at once.")
        params: list[tuple[str, str | int]] = [("limit", len(user_ids))]
        for user_id in user_ids:
            if not USER_ID.fullmatch(user_id):
                raise ValueError("Not a Clerk user ID.")
            params.append(("user_id", user_id))
        return await self._list(params, len(user_ids))

    async def _list(self, params: list[tuple[str, str | int]], limit: int) -> list[Account]:
        """GET /users with retries; keeps only well-formed user objects, at most `limit`."""
        attempt = 0
        while True:  # ends by returning or raising; at most max_retries + 1 tries
            try:
                response = await self._client.get("/users", params=params)
            except httpx.HTTPError as exc:  # timeout, connection refused, ...
                if attempt == self._max_retries:
                    raise AccountDirectoryError("clerk unreachable") from exc
                await asyncio.sleep(min(2.0**attempt, MAX_WAIT_S))
                attempt += 1
                continue
            if response.status_code == 429 or response.status_code >= 500:
                log.warning("clerk busy", extra={"status": response.status_code})
                if attempt == self._max_retries:
                    raise AccountDirectoryError(f"clerk {response.status_code}")
                await asyncio.sleep(min(2.0**attempt, MAX_WAIT_S))
                attempt += 1
                continue
            if response.status_code != 200:
                raise AccountDirectoryError(f"clerk {response.status_code}")
            try:
                items = response.json()
            except ValueError as exc:
                raise AccountDirectoryError("clerk reply is not JSON") from exc
            if not isinstance(items, list):
                raise AccountDirectoryError("clerk reply is not a list")
            accounts = []
            for item in items[:limit]:
                account = _account(item)
                if account is not None:
                    accounts.append(account)
            return accounts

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
