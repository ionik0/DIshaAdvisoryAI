"""Alpha DB access for quotas: one row per founder, kind and period, holding how many were used.

Every query is keyed by the founder's own user_id (CLAUDE.md rule 9).
"""

from __future__ import annotations

from datetime import date, datetime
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

# Each kind has its own current period (Free: sessions per week, quick tasks per day), so each
# kind is matched with its own start date, all in one round trip. A NULL start matches nothing.
_FOR_PERIODS: LiteralString = (
    "SELECT kind, used FROM allowance_usage WHERE user_id = :user_id AND ("
    "(kind = 'board_session' AND period_start = :board_session_start) "
    "OR (kind = 'deep_research' AND period_start = :deep_research_start) "
    "OR (kind = 'quick_task' AND period_start = :quick_task_start) "
    "OR (kind = 'call' AND period_start = :call_start)"
    ") FETCH FIRST :limit ROWS ONLY"
)

_FOR_ONE_PERIOD: LiteralString = (
    "SELECT used FROM allowance_usage "
    "WHERE user_id = :user_id AND kind = :kind AND period_start = :period_start"
)


# When a period started: a date for Free, the moment of purchase (UTC) for one-time plans. The
# column is an Oracle DATE, which holds the time too.
PeriodStart = datetime | date


async def use_one(
    alpha: Database, user_id: str, kind: str, period_start: PeriodStart, limit: int
) -> bool:
    """Take one unit. False when the limit is already reached."""
    params = {"user_id": user_id, "kind": kind, "period_start": period_start, "limit": limit}
    try:
        changed = await alpha.execute(_USE_ONE, params)
    except DuplicateRowError:
        # Another request inserted this period's row a moment ago; now it exists, so try again.
        changed = await alpha.execute(_USE_ONE, params)
    return changed == 1


async def give_back(alpha: Database, user_id: str, kind: str, period_start: PeriodStart) -> None:
    params = {"user_id": user_id, "kind": kind, "period_start": period_start}
    await alpha.execute(_GIVE_BACK, params)


async def used_in_periods(
    alpha: Database,
    user_id: str,
    board_session_start: PeriodStart | None,
    deep_research_start: PeriodStart | None,
    quick_task_start: PeriodStart | None,
    call_start: PeriodStart | None,
) -> list[Row]:
    """How many of each kind the founder used in that kind's current period."""
    params = {
        "user_id": user_id,
        "board_session_start": board_session_start,
        "deep_research_start": deep_research_start,
        "quick_task_start": quick_task_start,
        "call_start": call_start,
    }
    return await alpha.fetch_all(_FOR_PERIODS, params, limit=10)


async def used_in_period(
    alpha: Database, user_id: str, kind: str, period_start: PeriodStart
) -> int:
    """How many of one kind the founder used in one period."""
    params = {"user_id": user_id, "kind": kind, "period_start": period_start}
    row = await alpha.fetch_one(_FOR_ONE_PERIOD, params)
    return int(row["used"]) if row is not None else 0
