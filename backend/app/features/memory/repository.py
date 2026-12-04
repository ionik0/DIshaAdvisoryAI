"""Alpha DB access for business facts. Every query is keyed by business_id (rule 9); rows are
never removed, only marked (Rule 0)."""

from __future__ import annotations

from datetime import datetime
from typing import LiteralString

from app.core.ports import Database, Row

_LIST: LiteralString = (
    "SELECT fact_id, kind, value, status, created_at FROM business_facts "
    "WHERE business_id = :business_id AND status IN ('pending', 'confirmed') "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)

_GET_PENDING: LiteralString = (
    "SELECT fact_id, kind, value, status, created_at FROM business_facts "
    "WHERE fact_id = :fact_id AND business_id = :business_id AND status = 'pending'"
)

_INSERT: LiteralString = (
    "INSERT INTO business_facts (fact_id, business_id, kind, value, status, source_chat_id, "
    "created_at, decided_at) VALUES (:fact_id, :business_id, :kind, :value, :status, "
    ":source_chat_id, :created_at, :decided_at)"
)

_REPLACE_CONFIRMED: LiteralString = (
    "UPDATE business_facts SET status = 'replaced', decided_at = :now "
    "WHERE business_id = :business_id AND kind = :kind AND status = 'confirmed'"
)

_DECIDE: LiteralString = (
    "UPDATE business_facts SET status = :status, decided_at = :now "
    "WHERE fact_id = :fact_id AND business_id = :business_id AND status = 'pending'"
)


async def list_current(alpha: Database, business_id: str, limit: int) -> list[Row]:
    """Pending and confirmed facts, newest first."""
    return await alpha.fetch_all(_LIST, {"business_id": business_id}, limit=limit)


async def get_pending(alpha: Database, business_id: str, fact_id: str) -> Row | None:
    return await alpha.fetch_one(_GET_PENDING, {"fact_id": fact_id, "business_id": business_id})


async def add(alpha: Database, rows: list[dict[str, object]]) -> None:
    """Several facts in one round trip (rule 36)."""
    await alpha.execute_many(_INSERT, rows)


async def replace_confirmed(alpha: Database, business_id: str, kind: str, now: datetime) -> None:
    params = {"business_id": business_id, "kind": kind, "now": now}
    await alpha.execute(_REPLACE_CONFIRMED, params)


async def decide(
    alpha: Database, business_id: str, fact_id: str, status: str, now: datetime
) -> bool:
    """Mark a pending fact confirmed or rejected. False if it isn't pending (or isn't theirs)."""
    params = {"fact_id": fact_id, "business_id": business_id, "status": status, "now": now}
    return await alpha.execute(_DECIDE, params) == 1
