"""Alpha DB access for quotas: one row per founder, kind and period, holding how many were used
and how many unused sessions were carried into that period from the one before (Pro).

Every query is keyed by the founder's own user_id (CLAUDE.md rule 9).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import LiteralString

from app.core.db import DuplicateRowError
from app.core.ports import Database, Row

# Adds one only while below the limit, in one statement, so two requests at the same moment
# can't both take the last one. The first use in a period inserts the row with 1 and records
# how many sessions were carried into the period; after that the stored number counts, so the
# limit of a period never changes once it has begun.
_USE_ONE: LiteralString = (
    "MERGE INTO allowance_usage u "
    "USING (SELECT :user_id AS user_id, :kind AS kind, :period_start AS period_start FROM dual) s "
    "ON (u.user_id = s.user_id AND u.kind = s.kind AND u.period_start = s.period_start) "
    "WHEN MATCHED THEN UPDATE SET u.used = u.used + 1 WHERE u.used < :limit + u.carried_in "
    "WHEN NOT MATCHED THEN INSERT (user_id, kind, period_start, used, carried_in) "
    "VALUES (s.user_id, s.kind, s.period_start, 1, :carried_in)"
)

_GIVE_BACK: LiteralString = (
    "UPDATE allowance_usage SET used = used - 1 "
    "WHERE user_id = :user_id AND kind = :kind AND period_start = :period_start AND used > 0"
)

# Every kind of a plan shares one period, so one start finds this period's row of each kind.
_FOR_PERIOD: LiteralString = (
    "SELECT kind, used, carried_in FROM allowance_usage "
    "WHERE user_id = :user_id AND period_start = :period_start FETCH FIRST :limit ROWS ONLY"
)

_FOR_ONE_PERIOD: LiteralString = (
    "SELECT used, carried_in FROM allowance_usage "
    "WHERE user_id = :user_id AND kind = :kind AND period_start = :period_start"
)

# This period's row and the one before it, in one round trip, each labelled by the database so
# no dates are compared in Python.
_THIS_AND_PREVIOUS: LiteralString = (
    "SELECT CASE WHEN period_start = :current_start THEN 'current' ELSE 'previous' END AS which, "
    "used, carried_in FROM allowance_usage "
    "WHERE user_id = :user_id AND kind = :kind "
    "AND period_start IN (:current_start, :previous_start) FETCH FIRST :limit ROWS ONLY"
)


# When a period started: a date for Free, the moment of purchase (UTC) for paid plans. The
# column is an Oracle DATE, which holds the time too.
PeriodStart = datetime | date


@dataclass(frozen=True)
class Used:
    """One period's row: units used, and sessions carried into it from the period before."""

    used: int = 0
    carried_in: int = 0


def _used(row: Row) -> Used:
    return Used(used=int(row["used"]), carried_in=int(row["carried_in"]))


async def use_one(
    alpha: Database,
    user_id: str,
    kind: str,
    period_start: PeriodStart,
    limit: int,
    carried_in: int = 0,
) -> bool:
    """Take one unit. False when the limit (plus what was carried in) is already reached.
    `carried_in` is stored only by the first use of the period."""
    params = {
        "user_id": user_id,
        "kind": kind,
        "period_start": period_start,
        "limit": limit,
        "carried_in": carried_in,
    }
    try:
        changed = await alpha.execute(_USE_ONE, params)
    except DuplicateRowError:
        # Another request inserted this period's row a moment ago; now it exists, so try again.
        changed = await alpha.execute(_USE_ONE, params)
    return changed == 1


async def give_back(alpha: Database, user_id: str, kind: str, period_start: PeriodStart) -> None:
    params = {"user_id": user_id, "kind": kind, "period_start": period_start}
    await alpha.execute(_GIVE_BACK, params)


async def used_by_kind(alpha: Database, user_id: str, period_start: PeriodStart) -> dict[str, Used]:
    """This period's use of each kind, by kind name. A kind with nothing used has no entry."""
    params = {"user_id": user_id, "period_start": period_start}
    rows = await alpha.fetch_all(_FOR_PERIOD, params, limit=10)
    return {row["kind"]: _used(row) for row in rows}


async def used_in_period(
    alpha: Database, user_id: str, kind: str, period_start: PeriodStart
) -> Used:
    """One kind in one period (zeros when nothing was used yet)."""
    params = {"user_id": user_id, "kind": kind, "period_start": period_start}
    row = await alpha.fetch_one(_FOR_ONE_PERIOD, params)
    return _used(row) if row is not None else Used()


async def this_and_previous(
    alpha: Database,
    user_id: str,
    kind: str,
    current_start: PeriodStart,
    previous_start: PeriodStart,
) -> tuple[Used | None, Used | None]:
    """This period's row and the previous period's row; None for a row that doesn't exist."""
    params = {
        "user_id": user_id,
        "kind": kind,
        "current_start": current_start,
        "previous_start": previous_start,
    }
    rows = await alpha.fetch_all(_THIS_AND_PREVIOUS, params, limit=2)
    by_which = {row["which"]: _used(row) for row in rows}
    return by_which.get("current"), by_which.get("previous")
