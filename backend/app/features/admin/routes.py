"""/api/admin/*: the admin dashboard (admin API only, app/admin_main.py). Every endpoint needs a
signed-in person on the admin list (require_admin, set on the whole router); anyone else gets 404.
"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query

from app.core.db import Databases, get_databases
from app.core.ports import AccountDirectory, PaymentGateway
from app.features.admin import service
from app.features.admin.config import MAX_OFFSET, SEARCH_PATTERN
from app.features.admin.models import (
    ActivityOut,
    CallRow,
    CallsPage,
    FounderDetailOut,
    FoundersPage,
    OverviewOut,
)
from app.features.billing import service as billing
from app.features.billing.service import PaymentCheck
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/admin", tags=["admin"])

Admin = Annotated[CurrentUser, Depends(service.require_admin)]
Dbs = Annotated[Databases, Depends(get_databases)]
Accounts = Annotated[AccountDirectory, Depends(service.get_accounts)]
UserId = Annotated[str, Path(pattern=r"^user_[A-Za-z0-9]{1,59}$")]
Gateway = Annotated[PaymentGateway, Depends(billing.get_gateway)]
OrderId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]  # our order or autopay setup ID
RequestId = Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")]  # a call request
MaybeAccounts = Annotated[AccountDirectory | None, Depends(service.get_accounts_if_any)]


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


@router.get("/activity")
async def activity(admin: Admin, databases: Dbs) -> list[ActivityOut]:
    """The newest 50 things admins did."""
    return await service.activity(databases)
