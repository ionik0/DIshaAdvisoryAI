"""HTTP endpoints for the consent feature. Both need sign-in, but not consent."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import Counters
from app.features.consent import service
from app.features.consent.models import ConsentInput, ConsentStatus
from app.features.users import service as users
from app.features.users.service import CurrentUser, current_user

router = APIRouter(prefix="/consent", tags=["consent"])


@router.get("")
async def get_consent(
    user: Annotated[CurrentUser, Depends(current_user)],
    databases: Annotated[Databases, Depends(get_databases)],
    counters: Annotated[Counters, Depends(get_counters)],
) -> ConsentStatus:
    """The consent text, and whether the signed-in founder has accepted the current version.
    Every page asks this first, so it also records that the founder opened the app today."""
    status = await service.get_status(databases, user)
    if status.accepted:
        await users.mark_seen(databases, counters, user)
    return status


@router.post("", status_code=201)
async def give_consent(
    choice: ConsentInput,
    user: Annotated[CurrentUser, Depends(current_user)],
    databases: Annotated[Databases, Depends(get_databases)],
) -> ConsentStatus:
    """Accept the current text. Post again to change the anonymised-use choice."""
    return await service.record(databases, user, choice)
