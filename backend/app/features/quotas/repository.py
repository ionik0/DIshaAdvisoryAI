"""Alpha DB access for quotas: one row per founder, kind and period, holding how many were used.

Every query is keyed by the founder's own user_id (CLAUDE.md rule 9).
"""

from __future__ import annotations

from datetime import date
from typing import LiteralString

from app.core.db import DuplicateRowError
from app.core.ports import Database, Row

# Adds one only while below the limit, in one statement, so two requests at the same moment
# can't both take the last one. The first use in a period inserts the row with 1.
_USE_ONE: LiteralString = (
    "MERGE INTO allowance_usage u "
    "USING (SELECT :user_id AS user_id, :kind AS kind, :period_start AS period_start FROM dual) s "
    "ON (u.user_id = s.user_id AND u.kind = s.kind AND u.period_start = s.period_start) "
    "WHEN MATCHED THEN UPDATE SET u.used = u.used + 1 WHERE u.used < :limit "
    "WHEN NOT MATCHED THEN INSERT (user_id, kind, period_start, used) "
    "VALUES (s.user_id, s.kind, s.period_start, 1)"
)

_GIVE_BACK: LiteralString = (
    "UPDATE allowance_usage SET used = used - 1 "
    "WHERE user_id = :user_id AND kind = :kind AND period_start = :period_start AND used > 0"
)

_FOR_PERIOD: LiteralString = (
    "SELECT kind, used FROM allowance_usage "
    "WHERE user_id = :user_id AND period_start = :period_start FETCH FIRST :limit ROWS ONLY"
)


async def use_one(alpha: Database, user_id: str, kind: str, period_start: date, limit: int) -> bool:
    """Take one unit. False when the limit is already reached."""
    params = {"user_id": user_id, "kind": kind, "period_start": period_start, "limit": limit}
    try:
        changed = await alpha.execute(_USE_ONE, params)
    except DuplicateRowError:
        # Another request inserted this period's row a moment ago; now it exists, so try again.
        changed = await alpha.execute(_USE_ONE, params)
    return changed == 1


async def give_back(alpha: Database, user_id: str, kind: str, period_start: date) -> None:
    params = {"user_id": user_id, "kind": kind, "period_start": period_start}
    await alpha.execute(_GIVE_BACK, params)


async def used_in_period(alpha: Database, user_id: str, period_start: date) -> list[Row]:
    params = {"user_id": user_id, "period_start": period_start}
    return await alpha.fetch_all(_FOR_PERIOD, params, limit=10)
