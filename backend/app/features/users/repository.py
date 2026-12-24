"""Alpha DB access for the users feature. Every query is keyed by the user's own ID, except the
counts and lookups the admin dashboard uses (the admin API checks the admin list first)."""

from __future__ import annotations

from datetime import date, datetime
from typing import LiteralString

from app.core.ports import Database, Row

_SELECT: LiteralString = "SELECT user_id, created_at FROM users WHERE user_id = :user_id"

# MERGE adds the row only if it isn't there, so two first requests at the same moment
# can't create it twice or fail.
_INSERT_IF_MISSING: LiteralString = (
    "MERGE INTO users u USING dual ON (u.user_id = :user_id) "
    "WHEN NOT MATCHED THEN INSERT (user_id) VALUES (:user_id)"
)


# Written at most once a day per founder (the caller checks Redis first). The date check keeps a
# late request from moving the day back.
_MARK_SEEN: LiteralString = (
    "UPDATE users SET last_seen_on = :today WHERE user_id = :user_id "
    "AND (last_seen_on IS NULL OR last_seen_on < :today)"
)

_COUNTS: LiteralString = (
    "SELECT COUNT(*) AS founders, "
    "SUM(CASE WHEN created_at >= :week_ago THEN 1 ELSE 0 END) AS new_this_week, "
    "SUM(CASE WHEN last_seen_on = :today THEN 1 ELSE 0 END) AS active_today "
    "FROM users WHERE deleted_at IS NULL"
)

# Up to 20 founders at once (one admin page). The 20 bind names are written out so the SQL never
# changes; an unused one is NULL and matches nothing.
MAX_IDS = 20
_BY_IDS: LiteralString = (
    "SELECT user_id, created_at, last_seen_on, deleted_at FROM users WHERE user_id IN ("
    ":u0, :u1, :u2, :u3, :u4, :u5, :u6, :u7, :u8, :u9, "
    ":u10, :u11, :u12, :u13, :u14, :u15, :u16, :u17, :u18, :u19) "
    "FETCH FIRST :limit ROWS ONLY"
)


def id_params(user_ids: list[str]) -> dict[str, object]:
    """Binds :u0 to :u19 for an IN list of up to 20 user IDs (unused ones are NULL)."""
    if len(user_ids) > MAX_IDS:
        raise ValueError("At most 20 user IDs at once.")
    params: dict[str, object] = {f"u{i}": None for i in range(MAX_IDS)}
    for i, user_id in enumerate(user_ids):
        params[f"u{i}"] = user_id
    return params


async def mark_seen(alpha: Database, user_id: str, today: date) -> None:
    await alpha.execute(_MARK_SEEN, {"user_id": user_id, "today": today})


async def counts(alpha: Database, today: date, week_ago: datetime) -> Row:
    row = await alpha.fetch_one(_COUNTS, {"today": today, "week_ago": week_ago})
    if row is None:  # COUNT always returns a row; this keeps the type simple
        return {"founders": 0, "new_this_week": 0, "active_today": 0}
    return row


async def by_ids(alpha: Database, user_ids: list[str]) -> list[Row]:
    if not user_ids:
        return []
    return await alpha.fetch_all(_BY_IDS, id_params(user_ids), limit=MAX_IDS)


async def get_or_create(alpha: Database, user_id: str) -> Row:
    """The user's row, created on first sign-in. One round trip once the row exists."""
    row = await alpha.fetch_one(_SELECT, {"user_id": user_id})
    if row is None:
        await alpha.execute(_INSERT_IF_MISSING, {"user_id": user_id})
        row = await alpha.fetch_one(_SELECT, {"user_id": user_id})
    if row is None:
        raise RuntimeError("The user row is missing right after it was added.")
    return row
