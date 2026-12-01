"""HTTP endpoints for the businesses feature. All need sign-in; all but form-options also
need the founder's consent."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path

from app.core.config import Settings, app_settings
from app.core.db import Databases, get_databases
from app.features.businesses import service
from app.features.businesses.models import (
    BusinessInput,
    BusinessOut,
    CreatedBusiness,
    FormOptions,
)
from app.features.consent.service import require_consent
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/businesses", tags=["businesses"])

# Business IDs are 32 lower-case hex characters (uuid4().hex); anything else is a 422.
BusinessId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
Founder = Annotated[CurrentUser, Depends(require_consent)]
Dbs = Annotated[Databases, Depends(get_databases)]


@router.get("/form-options")
async def form_options() -> FormOptions:
    """Industries and sizes for the New Business form."""
    return service.form_options()


@router.post("", status_code=201)
async def create_business(
    data: BusinessInput,
    user: Founder,
    databases: Dbs,
    settings: Annotated[Settings, Depends(app_settings)],
) -> CreatedBusiness:
    """Create a business. The stage is set here, once. Numbers that don't fit the stage come
    back as warnings; the business is still created."""
    return await service.create(databases, user, data, settings.max_businesses_per_user)


@router.get("")
async def list_businesses(
    user: Founder, databases: Dbs, settings: Annotated[Settings, Depends(app_settings)]
) -> list[BusinessOut]:
    """The signed-in founder's businesses, newest first."""
    return await service.list_mine(databases, user, settings.max_businesses_per_user)


@router.get("/{business_id}")
async def get_business(business_id: BusinessId, user: Founder, databases: Dbs) -> BusinessOut:
    """One of the founder's own businesses. Someone else's gives 404, the same as a missing one."""
    return await service.get(databases, user, business_id)
