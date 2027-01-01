"""/api/admin/*: the admin dashboard (admin API only, app/admin_main.py). Every endpoint needs a
signed-in person on the admin list (require_admin, set on the whole router); anyone else gets 404.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query

from app.core.config import Settings, app_settings
from app.core.counters import get_counters
from app.core.db import Databases, get_databases
from app.core.ports import AccountDirectory, Counters, KnowledgeBase, PaymentGateway
from app.features.admin import evaluation_controls, evaluations, service
from app.features.admin.config import MAX_OFFSET, SEARCH_PATTERN
from app.features.admin.models import (
    ActivityOut,
    CallRow,
    CallsPage,
    DeletionsPage,
    FounderDetailOut,
    FoundersPage,
    OverviewOut,
    RestoreOut,
)
from app.features.billing import service as billing
from app.features.billing.service import PaymentCheck
from app.features.knowledge.service import get_knowledge
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/admin", tags=["admin"])
router.include_router(evaluation_controls.router)

Admin = Annotated[CurrentUser, Depends(service.require_admin)]
Dbs = Annotated[Databases, Depends(get_databases)]
Accounts = Annotated[AccountDirectory, Depends(service.get_accounts)]
UserId = Annotated[str, Path(pattern=r"^user_[A-Za-z0-9]{1,59}$")]
Gateway = Annotated[PaymentGateway, Depends(billing.get_gateway)]
OrderId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]  # our order or autopay setup ID
RequestId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]  # a call request
MaybeAccounts = Annotated[AccountDirectory | None, Depends(service.get_accounts_if_any)]
BusinessId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]
Knowledge = Annotated[KnowledgeBase | None, Depends(get_knowledge)]
AppSettings = Annotated[Settings, Depends(app_settings)]


@router.get("/evaluations")
async def evaluation_summary(
    admin: Admin, settings: AppSettings, counters: Annotated[Counters, Depends(get_counters)],
) -> evaluations.Dashboard:
    return await evaluations.dashboard(settings, counters)


@router.get("/overview")
async def overview(admin: Admin, databases: Dbs) -> OverviewOut:
    """Founders (total, new this week, active today), businesses, and plans bought."""
    return await service.overview(databases)


@router.get("/founders")
async def founders(
    admin: Admin,
    databases: Dbs,
    accounts: Accounts,
    q: Annotated[str | None, Query(pattern=SEARCH_PATTERN)] = None,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> FoundersPage:
    """20 founders, newest first, or those whose name, email or ID contains `q`."""
    return await service.founders_page(databases, accounts, admin, q, offset)


@router.get("/founders/{user_id}")
async def founder(admin: Admin, databases: Dbs, accounts: Accounts, user_id: UserId
                  ) -> FounderDetailOut:
    """One founder: plan, end date, autopay, tokens and last 20 payments (paid or waiting)."""
    return await service.founder_detail(databases, accounts, admin, user_id)


@router.post("/founders/{user_id}/payments/{order_id}/check")
async def check_payment(
    admin: Admin, databases: Dbs, gateway: Gateway, user_id: UserId, order_id: OrderId
) -> PaymentCheck:
    """Check with Razorpay: records the payment if Razorpay confirms it (never by hand)."""
    return await service.check_payment(databases, gateway, admin, user_id, order_id)


@router.get("/call-requests")
async def call_requests(
    admin: Admin,
    databases: Dbs,
    accounts: MaybeAccounts,
    status: Literal["open", "closed"] = "open",
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> CallsPage:
    """The Calls queue: open requests oldest first, or closed ones most recently closed first."""
    return await service.calls_page(databases, accounts, status == "closed", offset)


@router.post("/call-requests/{request_id}/done")
async def call_done(admin: Admin, databases: Dbs, request_id: RequestId) -> CallRow:
    """The call took place. The call stays used. 409 if already closed."""
    return await service.mark_call_done(databases, admin, request_id)


@router.post("/call-requests/{request_id}/cancel")
async def call_cancel(admin: Admin, databases: Dbs, request_id: RequestId) -> CallRow:
    """Cancel the request; the call goes back to the founder's plan. 409 if already closed."""
    return await service.cancel_call(databases, admin, request_id)


@router.get("/deletions")
async def deletions(
    admin: Admin,
    databases: Dbs,
    accounts: MaybeAccounts,
    kind: Literal["accounts", "businesses"] = "accounts",
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> DeletionsPage:
    """Deleted accounts, or businesses deleted on their own, waiting out their 30 days, soonest
    removed first."""
    return await service.deletions_page(databases, accounts, kind == "accounts", offset)


@router.post("/deletions/businesses/{business_id}/restore")
async def restore_business(
    admin: Admin, databases: Dbs, kb: Knowledge, settings: AppSettings, business_id: BusinessId
) -> RestoreOut:
    """Bring back a deleted business inside its 30 days (the KB first, then our database).
    `restored` is False, with the reason, if it can't be (nothing changes then)."""
    return await service.restore_business(
        databases, kb, settings.is_production, admin, business_id
    )


@router.post("/deletions/accounts/{user_id}/restore")
async def restore_account(
    admin: Admin, databases: Dbs, kb: Knowledge, settings: AppSettings, user_id: UserId
) -> RestoreOut:
    """Bring back a deleted account and the businesses deleted with it, inside its 30 days."""
    return await service.restore_account(databases, kb, settings.is_production, admin, user_id)


@router.get("/activity")
async def activity(admin: Admin, databases: Dbs) -> list[ActivityOut]:
    """The newest 50 things admins did."""
    return await service.activity(databases)
