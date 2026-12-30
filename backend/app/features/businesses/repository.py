"""Alpha DB access for businesses.

Every query filters by the owner's user_id (CLAUDE.md rule 9), so one founder can never read
another's business, and skips businesses marked deleted (soft delete, Rule 0).
"""

from __future__ import annotations

from datetime import datetime
from typing import LiteralString

from app.core.ports import Database, Row
from app.features.businesses.models import BusinessInput

_COUNT: LiteralString = (
    "SELECT COUNT(*) AS n FROM businesses WHERE user_id = :user_id AND deleted_at IS NULL"
)

_INSERT: LiteralString = (
    "INSERT INTO businesses (business_id, user_id, name, industry, business_size, team_size, "
    "capital_inr, users_count, paying_users, created_at, updated_at) "
    "VALUES (:business_id, :user_id, :name, :industry, :business_size, :team_size, "
    ":capital_inr, :users_count, :paying_users, :created_at, :created_at)"
)

_LIST: LiteralString = (
    "SELECT business_id, name, industry, business_size, team_size, capital_inr, users_count, "
    "paying_users, created_at FROM businesses "
    "WHERE user_id = :user_id AND deleted_at IS NULL "
    "ORDER BY created_at DESC FETCH FIRST :limit ROWS ONLY"
)

_GET: LiteralString = (
    "SELECT business_id, name, industry, business_size, team_size, capital_inr, users_count, "
    "paying_users, created_at FROM businesses "
    "WHERE business_id = :business_id AND user_id = :user_id AND deleted_at IS NULL"
)


# Admin overview only (the admin API checks the admin list first).
_COUNT_ALL: LiteralString = "SELECT COUNT(*) AS n FROM businesses WHERE deleted_at IS NULL"

MAX_IDS = 20
# Names of up to 20 businesses by ID (admin Calls queue). Unused binds are NULL, so the SQL text
# never changes with the input (rule 21).
_NAMES_BY_IDS: LiteralString = (
    "SELECT business_id, name FROM businesses WHERE business_id IN ("
    ":b0, :b1, :b2, :b3, :b4, :b5, :b6, :b7, :b8, :b9, "
    ":b10, :b11, :b12, :b13, :b14, :b15, :b16, :b17, :b18, :b19) "
    "FETCH FIRST :limit ROWS ONLY"
)


async def names_by_ids(alpha: Database, business_ids: list[str]) -> list[Row]:
    if not business_ids:
        return []
    if len(business_ids) > MAX_IDS:
        raise ValueError("At most 20 business IDs at once.")
    params: dict[str, object] = {f"b{i}": None for i in range(MAX_IDS)}
    for i, business_id in enumerate(business_ids):
        params[f"b{i}"] = business_id
    return await alpha.fetch_all(_NAMES_BY_IDS, params, limit=MAX_IDS)


async def count_all(alpha: Database) -> int:
    row = await alpha.fetch_one(_COUNT_ALL, {})
    return int(row["n"]) if row is not None else 0


async def count_active(alpha: Database, user_id: str) -> int:
    row = await alpha.fetch_one(_COUNT, {"user_id": user_id})
    return int(row["n"]) if row else 0


async def add(alpha: Database, row: dict[str, object]) -> None:
    await alpha.execute(_INSERT, row)


async def list_for_owner(alpha: Database, user_id: str, limit: int) -> list[Row]:
    return await alpha.fetch_all(_LIST, {"user_id": user_id}, limit=limit)


async def get_for_owner(alpha: Database, user_id: str, business_id: str) -> Row | None:
    return await alpha.fetch_one(_GET, {"business_id": business_id, "user_id": user_id})


def new_row(
    business_id: str, user_id: str, created_at: datetime, data: BusinessInput
) -> dict[str, object]:
    """The values for one INSERT, with the API's field names mapped to column names."""
    return {
        "business_id": business_id,
        "user_id": user_id,
        "name": data.name,
        "industry": data.industry.value,
        "business_size": data.size.value,
        "team_size": data.team_size,
        "capital_inr": data.capital_inr,
        "users_count": data.users,
        "paying_users": data.paying_users,
        "created_at": created_at,
    }
