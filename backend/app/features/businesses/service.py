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
from app.features.businesses.models import (
    BusinessInput,
    BusinessOut,
    CreatedBusiness,
    FormOptions,
)
from app.features.stages import service as stages
from app.features.users.service import CurrentUser

__all__ = [
    "BusinessInput",
    "BusinessOut",
    "CreatedBusiness",
    "FormOptions",
    "create",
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
) -> CreatedBusiness:
    """Create a business with its stage. Numbers that don't fit the stage give warnings,
    never a refusal. (The users row exists: require_consent only passes after consent, and
    consent creates it.)"""
    alpha = databases.get("alpha")
    if await repository.count_active(alpha, user.user_id) >= max_per_user:
        raise ApiError(409, "business_limit", "You have reached the most businesses allowed.")

    business_id = uuid.uuid4().hex
    created_at = datetime.now(UTC)
    stage_db = stages.stage_db(data.stage)
    row = repository.new_row(business_id, user.user_id, stage_db, created_at, data)
    await repository.add(alpha, row)
    log.info("business created", extra={"stage": int(data.stage)})

    fit = stages.check_fit(
        data.stage,
        stages.FitInput(
            capital_inr=data.capital_inr,
            team_size=data.team_size,
            users=data.users,
            paying_users=data.paying_users,
        ),
    )
    business = BusinessOut(
        business_id=business_id,
        name=data.name,
        industry=data.industry,
        size=data.size,
        team_size=data.team_size,
        stage=data.stage,
        stage_name=stages.get_stage(data.stage).name,
        capital_inr=data.capital_inr,
        users=data.users,
        paying_users=data.paying_users,
        created_at=created_at,
    )
    return CreatedBusiness(business=business, warnings=fit.warnings)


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
    stage = int(row["stage"])
    return BusinessOut(
        business_id=row["business_id"],
        name=row["name"],
        industry=row["industry"],
        size=row["business_size"],
        team_size=int(row["team_size"]),
        stage=stage,
        stage_name=stages.get_stage(stage).name,
        capital_inr=_whole(row["capital_inr"]),
        users=_whole(row["users_count"]),
        paying_users=_whole(row["paying_users"]),
        created_at=row["created_at"],
    )


def _whole(value: object) -> int | None:
    """Oracle NUMBER arrives as Decimal; these columns hold whole numbers."""
    return None if value is None else int(value)  # type: ignore[arg-type]
