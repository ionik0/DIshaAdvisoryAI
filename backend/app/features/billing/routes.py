"""Billing endpoints. Buying needs sign-in and consent; the webhook is called by Razorpay."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path, Request

from app.core.config import Settings, app_settings
from app.core.db import Databases, get_databases
from app.core.ports import PaymentGateway
from app.features.billing import service
from app.features.billing.models import (
    ActivePlan,
    BuyInput,
    BuyTokensInput,
    CheckoutOut,
    MyPlanOut,
    OrderOut,
)
from app.features.billing.service import active_plan, get_gateway
from app.features.consent.service import require_consent
from app.features.users.service import CurrentUser

router = APIRouter(prefix="/billing", tags=["billing"])
webhook_router = APIRouter(prefix="/billing", tags=["billing"])  # public: see app/main.py


@router.get("/me")
async def my_plan(
    request: Request,
    user: Annotated[CurrentUser, Depends(require_consent)],
    active: Annotated[ActivePlan, Depends(active_plan)],
    databases: Annotated[Databases, Depends(get_databases)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> MyPlanOut:
    """The plan you are on, when it ends, your tokens, and what you can buy now."""
    payments_on = request.app.state.payments is not None
    return await service.my_plan(databases, user, active, payments_on, settings)


@router.post("/orders")
async def buy(
    data: BuyInput,
    user: Annotated[CurrentUser, Depends(require_consent)],
    active: Annotated[ActivePlan, Depends(active_plan)],
    databases: Annotated[Databases, Depends(get_databases)],
    gateway: Annotated[PaymentGateway, Depends(get_gateway)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> CheckoutOut:
    """Start buying a plan. Send the founder to `payment_url` to pay. Pro monthly is autopay:
    they pay the first month and allow the next ones."""
    return await service.buy_plan(databases, gateway, settings, user, active, data)


@router.post("/tokens")
async def buy_tokens(
    data: BuyTokensInput,
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    gateway: Annotated[PaymentGateway, Depends(get_gateway)],
    settings: Annotated[Settings, Depends(app_settings)],
) -> CheckoutOut:
    """Start buying 1 session token, or 5 for the price of 4.5."""
    return await service.buy_tokens(databases, gateway, settings, user, data)


@router.post("/orders/{order_id}/check")
async def check(
    order_id: Annotated[str, Path(pattern=r"^[0-9a-f]{32}$")],
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    gateway: Annotated[PaymentGateway, Depends(get_gateway)],
) -> OrderOut:
    """Has this order been paid? Asks Razorpay if we have not heard yet."""
    return await service.check_order(databases, gateway, user, order_id)


@router.post("/autopay/cancel", status_code=204)
async def cancel_autopay(
    user: Annotated[CurrentUser, Depends(require_consent)],
    databases: Annotated[Databases, Depends(get_databases)],
    gateway: Annotated[PaymentGateway, Depends(get_gateway)],
) -> None:
    """Turn autopay off. You keep your plan until the month you paid for ends."""
    await service.cancel_autopay(databases, gateway, user)


@webhook_router.post("/webhook", include_in_schema=False)
async def webhook(
    request: Request,
    databases: Annotated[Databases, Depends(get_databases)],
    gateway: Annotated[PaymentGateway, Depends(get_gateway)],
    signature: Annotated[str, Header(alias="X-Razorpay-Signature", max_length=200)] = "",
) -> dict[str, str]:
    """Razorpay tells us about a payment. The signature is checked over the raw body."""
    await service.webhook(databases, gateway, await request.body(), signature)
    return {"status": "ok"}
