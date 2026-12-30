"""Alpha DB access for call requests. Every query is keyed by business_id (rule 9), except the
admin queue below: the admin API reads open requests across all businesses (ANSWERS 130).

Nothing here deletes a row: a request is closed by changing its status. The privacy deletion job
removes a deleted business's requests together with its other rows."""

from __future__ import annotations

from datetime import datetime
from typing import LiteralString

from app.core.ports import Database, Row

_LIST: LiteralString = (
    "SELECT request_id, business_id, note, status, created_at, closed_at "
    "FROM call_requests WHERE business_id = :business_id "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)

_GET: LiteralString = (
    "SELECT request_id, business_id, user_id, note, status, period_start, created_at, closed_at "
    "FROM call_requests WHERE request_id = :request_id AND business_id = :business_id"
)

_INSERT: LiteralString = (
    "INSERT INTO call_requests (request_id, business_id, user_id, note, status, period_start, "
    "created_at, closed_at) VALUES (:request_id, :business_id, :user_id, :note, 'requested', "
    ":period_start, :created_at, NULL)"
)

# Only an open request can be cancelled, so two cancels at once give the call back only once.
_CANCEL: LiteralString = (
    "UPDATE call_requests SET status = 'cancelled', closed_at = :now "
    "WHERE request_id = :request_id AND business_id = :business_id AND status = 'requested'"
)


# --- admin queue (admin API only, ANSWERS 129-130) ----------------------------------------------

_QUEUE_OPEN: LiteralString = (
    "SELECT request_id, business_id, user_id, note, status, created_at, closed_at "
    "FROM call_requests WHERE status = 'requested' "
    "ORDER BY created_at, request_id OFFSET :offset ROWS FETCH FIRST :limit ROWS ONLY"
)

_QUEUE_CLOSED: LiteralString = (
    "SELECT request_id, business_id, user_id, note, status, created_at, closed_at "
    "FROM call_requests WHERE status IN ('done', 'cancelled') "
    "ORDER BY closed_at DESC, request_id OFFSET :offset ROWS FETCH FIRST :limit ROWS ONLY"
)

_COUNT_OPEN: LiteralString = "SELECT COUNT(*) AS n FROM call_requests WHERE status = 'requested'"

_GET_BY_ID: LiteralString = (
    "SELECT request_id, business_id, user_id, note, status, period_start, created_at, closed_at "
    "FROM call_requests WHERE request_id = :request_id"
)

# Like _CANCEL: only from "requested", so a request is closed once.
_MARK_DONE: LiteralString = (
    "UPDATE call_requests SET status = 'done', closed_at = :now "
    "WHERE request_id = :request_id AND business_id = :business_id AND status = 'requested'"
)


async def queue(alpha: Database, closed: bool, offset: int, limit: int) -> list[Row]:
    """Open requests oldest first, or closed ones most recently closed first."""
    sql = _QUEUE_CLOSED if closed else _QUEUE_OPEN
    return await alpha.fetch_all(sql, {"offset": offset}, limit=limit)


async def count_open(alpha: Database) -> int:
    row = await alpha.fetch_one(_COUNT_OPEN, {})
    return int(row["n"]) if row is not None else 0


async def get_by_id(alpha: Database, request_id: str) -> Row | None:
    return await alpha.fetch_one(_GET_BY_ID, {"request_id": request_id})


async def mark_done(alpha: Database, business_id: str, request_id: str, now: datetime) -> bool:
    """Close an open request as done. False when it was not open (any more)."""
    params = {"request_id": request_id, "business_id": business_id, "now": now}
    return await alpha.execute(_MARK_DONE, params) == 1


async def list_for_business(alpha: Database, business_id: str, limit: int) -> list[Row]:
    """The business's call requests, newest first."""
    return await alpha.fetch_all(_LIST, {"business_id": business_id}, limit=limit)


async def get(alpha: Database, business_id: str, request_id: str) -> Row | None:
    return await alpha.fetch_one(_GET, {"request_id": request_id, "business_id": business_id})


async def add(alpha: Database, row: dict[str, object]) -> None:
    await alpha.execute(_INSERT, row)


async def cancel(alpha: Database, business_id: str, request_id: str, now: datetime) -> bool:
    """Close an open request. False when it was not open (any more)."""
    params = {"request_id": request_id, "business_id": business_id, "now": now}
    return await alpha.execute(_CANCEL, params) == 1
