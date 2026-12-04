"""HTTP endpoints for business facts. All need sign-in and consent, and the business must be
the founder's (404 otherwise)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.db import Databases, get_databases
from app.features.consent.service import require_consent
from app.features.memory import service
from app.features.memory.config import FactKind
from app.features.memory.models import FactOut, FactsOut, SetFactInput
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/businesses/{business_id}/facts", tags=["memory"])

HexId = Path(pattern=r"^[0-9a-f]{32}$")
Founder = Annotated[CurrentUser, Depends(require_consent)]
Dbs = Annotated[Databases, Depends(get_databases)]


@router.get("")
async def list_facts(
    business_id: Annotated[str, HexId], user: Founder, databases: Dbs
) -> FactsOut:
    """Confirmed facts (the board uses these) and pending ones (waiting for you)."""
    return await service.list_facts(databases, user, business_id)


@router.post("/{fact_id}/confirm")
async def confirm_fact(
    business_id: Annotated[str, HexId], fact_id: Annotated[str, HexId], user: Founder,
    databases: Dbs,
) -> FactOut:
    """Confirm a pending fact; it replaces any older value of the same kind."""
    return await service.decide(databases, user, business_id, fact_id, confirm=True)


@router.post("/{fact_id}/reject")
async def reject_fact(
    business_id: Annotated[str, HexId], fact_id: Annotated[str, HexId], user: Founder,
    databases: Dbs,
) -> FactOut:
    """Reject a pending fact; the board never uses it."""
    return await service.decide(databases, user, business_id, fact_id, confirm=False)


@router.post("/set/{kind}")
async def set_fact(
    business_id: Annotated[str, HexId], kind: FactKind, data: SetFactInput, user: Founder,
    databases: Dbs,
) -> FactOut:
    """Set or correct one fact yourself; it is confirmed at once."""
    return await service.set_fact(databases, user, business_id, kind, data.value)
