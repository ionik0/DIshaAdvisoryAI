"""Alpha DB access for the admin activity log. Nothing here deletes or changes an entry; the DPDP
deletion job only removes the founder's ID from entries about them (privacy feature)."""

from __future__ import annotations

from typing import LiteralString

from app.core.ports import Database, Row

_ADD: LiteralString = (
    "INSERT INTO admin_activity (activity_id, admin_user_id, action, subject_user_id, created_at) "
    "VALUES (:activity_id, :admin_user_id, :action, :subject_user_id, :created_at)"
)

_RECENT: LiteralString = (
    "SELECT activity_id, admin_user_id, action, subject_user_id, created_at FROM admin_activity "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)


async def add(alpha: Database, row: dict[str, object]) -> None:
    await alpha.execute(_ADD, row)


async def recent(alpha: Database, limit: int) -> list[Row]:
    return await alpha.fetch_all(_RECENT, {}, limit=limit)
