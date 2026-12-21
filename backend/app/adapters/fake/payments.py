"""Fake PaymentGateway for tests: no network, no real key. Tests set what the provider says."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.core.ports import (
    BadSignatureError,
    PaymentError,
    PaymentGateway,
    PaymentLink,
    PaymentState,
    SubscriptionState,
)

GOOD_SIGNATURE = "good"


class FakePaymentGateway(PaymentGateway):
    def __init__(self) -> None:
        self.created: list[dict[str, Any]] = []  # every create_link call
        self.asked: list[str] = []  # every get_link call
        self.state: PaymentState | None = None  # what get_link and read_webhook answer
        # What get_subscription answers; read_webhook too, when `state` is not set.
        self.subscription: SubscriptionState | None = None
        self.plans_made: list[tuple[str, int]] = []
        self.subscribed: list[dict[str, Any]] = []
        self.cancelled: list[str] = []
        self.error: PaymentError | None = None  # raised by the next calls, if set
        self.closed = False

    async def create_link(
        self,
        order_id: str,
        amount_paise: int,
        description: str,
        return_url: str,
        expires_at: datetime,
    ) -> PaymentLink:
        if self.error is not None:
            raise self.error
        self.created.append({
            "order_id": order_id, "amount_paise": amount_paise, "description": description,
            "return_url": return_url, "expires_at": expires_at,
        })
        return PaymentLink(link_id="plink_new", url="https://rzp.io/i/new")

    async def get_link(self, link_id: str) -> PaymentState:
        self.asked.append(link_id)
        if self.error is not None:
            raise self.error
        if self.state is None:
            raise PaymentError("no state set in the fake")
        return self.state

    async def create_monthly_plan(self, name: str, amount_paise: int) -> str:
        if self.error is not None:
            raise self.error
        self.plans_made.append((name, amount_paise))
        return "plan_new"

    async def create_subscription(
        self, provider_plan_id: str, months: int, expires_at: datetime
    ) -> PaymentLink:
        if self.error is not None:
            raise self.error
        self.subscribed.append(
            {"plan": provider_plan_id, "months": months, "expires_at": expires_at}
        )
        return PaymentLink(link_id="sub_new", url="https://rzp.io/i/sub")

    async def get_subscription(self, subscription_id: str) -> SubscriptionState:
        self.asked.append(subscription_id)
        if self.subscription is None:
            raise PaymentError("no subscription set in the fake")
        return self.subscription

    async def cancel_subscription(self, subscription_id: str) -> None:
        if self.error is not None:
            raise self.error
        self.cancelled.append(subscription_id)

    def read_webhook(
        self, body: bytes, signature: str
    ) -> PaymentState | SubscriptionState | None:
        if signature != GOOD_SIGNATURE:
            raise BadSignatureError("wrong signature")
        if self.error is not None:
            raise self.error
        return self.state or self.subscription

    async def close(self) -> None:
        self.closed = True
