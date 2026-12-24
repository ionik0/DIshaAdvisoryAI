"""Alpha DB access for call requests. Every query is keyed by business_id (rule 9).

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
