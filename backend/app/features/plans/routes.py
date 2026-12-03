"""HTTP endpoints for plans. The frontend reads the plan table from here (slice rule 6)."""

from __future__ import annotations

from fastapi import APIRouter

from app.core.security import ApiError
from app.features.plans import service
from app.features.plans.models import Catalogue, Plan

router = APIRouter(prefix="/plans", tags=["plans"])


@router.get("")
async def list_plans() -> Catalogue:
    """Every plan and token type. ``draft`` is true while prices and counts are not final."""
    return service.catalogue()


@router.get("/{plan_id}")
async def get_plan(plan_id: str) -> Plan:
    """One plan."""
    try:
        return service.get_plan(plan_id)
    except service.UnknownPlanError as exc:
        raise ApiError(404, "not_found", "Plan not found.") from exc
