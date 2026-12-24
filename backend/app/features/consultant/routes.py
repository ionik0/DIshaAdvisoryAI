"""Consultant calls: the Personalised Call page (/api/consultant) and a business's requests for
an included call (/api/businesses/{business_id}/call-requests). All need sign-in and consent; the
business must be the founder's (else 404)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.config import Settings, app_settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import Counters
from app.features.billing.service import ActivePlan, active_plan
from app.features.consent.service import require_consent
from app.features.consultant import service
from app.features.consultant.models import CallRequestInput, CallRequestOut, ConsultantOut
from app.features.users.service import CurrentUser

router = APIRouter(tags=["consultant"])

Founder = Annotated[CurrentUser, Depends(require_consent)]
Dbs = Annotated[Databases, Depends(get_databases)]
BusinessId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
RequestId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]


@router.get("/consultant")
async def consultant_page(
    user: Founder,
    databases: Dbs,
    active: Annotated[ActivePlan, Depends(active_plan)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> ConsultantOut:
    """Disha's contact details (empty until Disha gives them), the calls your plan has left, and
    the price of an extra call on Topmate."""
    return await service.consultant_page(settings, databases, user, active)


@router.get("/businesses/{business_id}/call-requests")
async def list_call_requests(
    business_id: BusinessId, user: Founder, databases: Dbs
) -> list[CallRequestOut]:
    """The business's call requests, newest first (at most 20)."""
    return await service.requests_of(databases, user, business_id)


@router.post("/businesses/{business_id}/call-requests", status_code=201)
async def request_call(
    business_id: BusinessId,
    data: CallRequestInput,
    user: Founder,
    databases: Dbs,
    counters: Annotated[Counters, Depends(get_counters)],
    active: Annotated[ActivePlan, Depends(active_plan)],
) -> CallRequestOut:
    """Request one of your plan's included calls; Disha gets in touch through your sign-in email.
    403 on the Free plan, 403 or 429 when the plan's calls are used up."""
    return await service.request_call(databases, counters, user, active, business_id, data)


@router.post("/businesses/{business_id}/call-requests/{request_id}/cancel")
async def cancel_call_request(
    business_id: BusinessId,
    request_id: RequestId,
    user: Founder,
    databases: Dbs,
    counters: Annotated[Counters, Depends(get_counters)],
) -> CallRequestOut:
    """Cancel an open request; the call goes back to your plan. 409 if it is already closed."""
    return await service.cancel(databases, counters, user, business_id, request_id)
