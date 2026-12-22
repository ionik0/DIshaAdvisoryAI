"""HTTP endpoints for quotas. Needs sign-in and consent."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings, app_settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import Counters
from app.features.billing.service import ActivePlan, active_plan
from app.features.consent.service import require_consent
from app.features.quotas import service
from app.features.quotas.models import UsageOut
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/quotas", tags=["quotas"])


@router.get("/me")
async def my_usage(
    user: Annotated[CurrentUser, Depends(require_consent)],
    active: Annotated[ActivePlan, Depends(active_plan)],
    databases: Annotated[Databases, Depends(get_databases)],
    counters: Annotated[Counters, Depends(get_counters)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> UsageOut:
    """What you have used and have left on your plan, when it refills, and your fair use today."""
    return await service.usage(
        databases,
        counters,
        user,
        active,
        settings.fair_use_sessions_per_day,
        settings.fair_use_quick_tasks_per_day,
    )
