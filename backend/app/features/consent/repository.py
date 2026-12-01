"""Alpha DB access for consent. Rows are only ever added, never changed: together they are the
record of what each founder agreed to, and when."""

from __future__ import annotations

from typing import LiteralString

from app.core.ports import Database, Row

_LATEST: LiteralString = (
    "SELECT version, anonymised_use, created_at FROM consent_records "
    "WHERE user_id = :user_id ORDER BY created_at DESC FETCH FIRST 1 ROWS ONLY"
)

_INSERT: LiteralString = (
    "INSERT INTO consent_records (record_id, user_id, version, anonymised_use) "
    "VALUES (:record_id, :user_id, :version, :anonymised_use)"
)


async def latest(alpha: Database, user_id: str) -> Row | None:
    """The founder's most recent choice, or None if they never gave one."""
    return await alpha.fetch_one(_LATEST, {"user_id": user_id})


async def add(
    alpha: Database, record_id: str, user_id: str, version: str, anonymised_use: bool
) -> None:
    """Record one choice."""
    params = {
        "record_id": record_id,
        "user_id": user_id,
        "version": version,
        "anonymised_use": anonymised_use,
    }
    await alpha.execute(_INSERT, params)
