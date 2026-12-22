"""Privacy endpoints: a founder deletes one business or their account (DPDP).

Both hide the data at once (in the KB too, when it is set up); the deletion job removes it for
good after 30 days. Both need
sign-in. Deleting a business also needs consent (like every other business action); deleting
the account does not, so a founder who never accepted the terms can still leave.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request

from app.core.db import Databases, get_databases
from app.core.ports import KnowledgeBase
from app.features.consent.service import require_consent
from app.features.knowledge.service import get_knowledge
from app.features.privacy import service
from app.features.privacy.models import DeleteAccountInput, DeleteBusinessInput, DeletionOut
from app.features.users.service import CurrentUser, current_user

router = APIRouter(prefix="/privacy", tags=["privacy"])


@router.post("/businesses/{business_id}/delete")
async def delete_business(
    business_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
    data: DeleteBusinessInput,
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge)],
) -> DeletionOut:
    """Delete one of your businesses: hidden now, removed for good after 30 days. Type its
    name in `confirm_name`."""
    return await service.delete_business(databases, user, business_id, data, kb=kb)


@router.post("/account/delete")
async def delete_account(
    request: Request,
    data: DeleteAccountInput,
    user: Annotated[CurrentUser, Depends(current_user)],
    databases: Annotated[Databases, Depends(get_databases)],
    kb: Annotated[KnowledgeBase | None, Depends(get_knowledge)],
) -> DeletionOut:
    """Delete your account and all your businesses: hidden now, removed for good after 30
    days, with your sign-in account. Autopay is turned off first. Type DELETE in `confirm`."""
    payments = request.app.state.payments
    return await service.delete_account(databases, payments, user, data, kb=kb)
