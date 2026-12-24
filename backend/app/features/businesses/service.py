"""The businesses feature's public entry point (other features call only this file).

A founder can only ever see their own businesses: every query filters by their user ID, and a
business that isn't theirs (or doesn't exist) is "not found" (404), never "forbidden" (403),
so business IDs can't be probed (CLAUDE.md rule 23).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from app.core.db import Databases
from app.core.ports import Row
from app.core.security import ApiError
from app.features.businesses import repository
from app.features.businesses.config import FORM_OPTIONS
from app.features.businesses.models import BusinessInput, BusinessOut, FormOptions
from app.features.users.service import CurrentUser

__all__ = [
    "BusinessInput",
    "BusinessOut",
    "FormOptions",
    "count_all",
    "count_of_owner",
    "create",
    "names_by_id",
    "form_options",
    "get",
    "list_mine",
]

log = logging.getLogger(__name__)


def form_options() -> FormOptions:
    """Industries and sizes for the New Business form."""
    return FORM_OPTIONS


async def create(
    databases: Databases, user: CurrentUser, data: BusinessInput, max_per_user: int
) -> BusinessOut:
    """Create a business. (The users row exists: require_consent only passes after consent,
    and consent creates it.)"""
    alpha = databases.get("alpha")
    if await repository.count_active(alpha, user.user_id) >= max_per_user:
        raise ApiError(409, "business_limit", "You have reached the most businesses allowed.")

    business_id = uuid.uuid4().hex
    created_at = datetime.now(UTC)
    await repository.add(alpha, repository.new_row(business_id, user.user_id, created_at, data))
    log.info("business created")
    return BusinessOut(
        business_id=business_id,
        name=data.name,
        industry=data.industry,
        size=data.size,
        team_size=data.team_size,
        capital_inr=data.capital_inr,
        users=data.users,
        paying_users=data.paying_users,
        created_at=created_at,
    )


async def count_all(databases: Databases) -> int:
    """Businesses not deleted, across all founders (admin overview)."""
    return await repository.count_all(databases.get("alpha"))


async def count_of_owner(databases: Databases, user_id: str) -> int:
    """One founder's businesses that are not deleted (admin founder page). No names: the admin
    page doesn't need them."""
    return await repository.count_active(databases.get("alpha"), user_id)


async def names_by_id(databases: Databases, business_ids: list[str]) -> dict[str, str]:
    """Business names for up to 20 IDs (admin Calls queue), deleted ones included, so a request
    still shows its business while the deletion waits out its 30 days."""
    unique = list(dict.fromkeys(business_ids))  # keep the order, drop repeats
    rows = await repository.names_by_ids(databases.get("alpha"), unique)
    return {row["business_id"]: row["name"] for row in rows}


async def list_mine(databases: Databases, user: CurrentUser, limit: int) -> list[BusinessOut]:
    """The founder's businesses, newest first."""
    rows = await repository.list_for_owner(databases.get("alpha"), user.user_id, limit)
    return [_to_out(row) for row in rows]


async def get(databases: Databases, user: CurrentUser, business_id: str) -> BusinessOut:
    """One of the founder's businesses. 404 if it isn't theirs or doesn't exist."""
    row = await repository.get_for_owner(databases.get("alpha"), user.user_id, business_id)
    if row is None:
        raise ApiError(404, "not_found", "Business not found.")
    return _to_out(row)


def _to_out(row: Row) -> BusinessOut:
    return BusinessOut(
        business_id=row["business_id"],
        name=row["name"],
        industry=row["industry"],
        size=row["business_size"],
        team_size=int(row["team_size"]),
        capital_inr=_whole(row["capital_inr"]),
        users=_whole(row["users_count"]),
        paying_users=_whole(row["paying_users"]),
        created_at=row["created_at"],
    )


def _whole(value: object) -> int | None:
    """Oracle NUMBER arrives as Decimal; these columns hold whole numbers."""
    return None if value is None else int(value)  # type: ignore[arg-type]
