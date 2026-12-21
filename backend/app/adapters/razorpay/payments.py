"""Razorpay adapter for the PaymentGateway port, over HTTPS with httpx: Payment Links for one
payment, Subscriptions for autopay.

The founder pays on Razorpay's own page, so card and UPI details never reach us. Rule 29: HTTPS
only, a time limit on every call, replies treated as untrusted. Calls are not retried: a failed
"create" lets the founder press Buy again, and a failed "is it paid?" is asked again by the page.
Nothing from a reply is logged except the status code.

API: https://razorpay.com/docs/api/payments/payment-links/
     https://razorpay.com/docs/api/payments/subscriptions/
Webhooks: https://razorpay.com/docs/webhooks/validate-test/
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.ports import (
    BadSignatureError,
    PaymentError,
    PaymentGateway,
    PaymentLink,
    PaymentState,
    SubscriptionState,
)

log = logging.getLogger(__name__)

PAID_EVENT = "payment_link.paid"
CHARGED_EVENT = "subscription.charged"  # sent for every paid month, the first one included
# After "halted" (four failed charges) Razorpay stops charging by itself.
ENDED_EVENTS = frozenset(
    {"subscription.cancelled", "subscription.completed", "subscription.halted"}
)
ENDED_STATUSES = frozenset({"cancelled", "completed", "halted", "expired"})
# IDs look like "plink_ExjpAUN3gVHrPJ". Checked before one goes into a URL or our database.
_LINK_ID = re.compile(r"plink_[A-Za-z0-9]{1,34}")
_PAYMENT_ID = re.compile(r"pay_[A-Za-z0-9]{1,36}")
_PLAN_ID = re.compile(r"plan_[A-Za-z0-9]{1,34}")
_SUBSCRIPTION_ID = re.compile(r"sub_[A-Za-z0-9]{1,36}")


class RazorpayGateway(PaymentGateway):
    def __init__(
        self,
        key_id: str,
        key_secret: str,
        webhook_secret: str,
        api_url: str,
        timeout_s: float,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if not api_url.startswith("https://"):
            raise ValueError("The Razorpay API URL must start with https://.")
        self._webhook_secret = webhook_secret
        self._client = client or httpx.AsyncClient(
            base_url=api_url, timeout=timeout_s, auth=(key_id, key_secret)
        )

    async def create_link(
        self,
        order_id: str,
        amount_paise: int,
        description: str,
        return_url: str,
        expires_at: datetime,
    ) -> PaymentLink:
        body = {
            "amount": amount_paise,  # paise: Rs 299 is 29900
            "currency": "INR",
            "accept_partial": False,  # all or nothing
            "reference_id": order_id,  # comes back to us in the webhook
            "description": description,
            "expire_by": int(expires_at.timestamp()),
            "callback_url": return_url,
            "callback_method": "get",
        }
        data = await self._call("POST", "/payment_links", body)
        return _page(data, _LINK_ID)

    async def get_link(self, link_id: str) -> PaymentState:
        if not _LINK_ID.fullmatch(link_id):
            raise ValueError("Not a Razorpay payment link ID.")
        link = await self._call("GET", f"/payment_links/{link_id}", None)
        payments = link.get("payments")  # null until paid, then a list
        payment_id = None
        if isinstance(payments, list):
            for payment in payments:
                if isinstance(payment, dict) and payment.get("status") == "captured":
                    payment_id = payment.get("payment_id")
        return _state(link, payment_id)

    async def create_monthly_plan(self, name: str, amount_paise: int) -> str:
        body = {
            "period": "monthly",
            "interval": 1,
            "item": {"name": name, "amount": amount_paise, "currency": "INR"},
        }
        plan_id = (await self._call("POST", "/plans", body)).get("id")
        if not isinstance(plan_id, str) or not _PLAN_ID.fullmatch(plan_id):
            raise PaymentError("unreadable reply")
        return plan_id

    async def create_subscription(
        self, provider_plan_id: str, months: int, expires_at: datetime
    ) -> PaymentLink:
        # No start_at: the first month is charged when the founder allows autopay.
        body = {
            "plan_id": provider_plan_id,
            "total_count": months,
            "quantity": 1,
            "expire_by": int(expires_at.timestamp()),
            "customer_notify": True,  # Razorpay tells the founder before each charge
        }
        return _page(await self._call("POST", "/subscriptions", body), _SUBSCRIPTION_ID)

    async def get_subscription(self, subscription_id: str) -> SubscriptionState:
        _check_subscription_id(subscription_id)
        subscription = await self._call("GET", f"/subscriptions/{subscription_id}", None)
        status = subscription.get("status")
        if status != "active":  # no paid month to report, or the current one is not paid yet
            return SubscriptionState(subscription_id, ended=status in ENDED_STATUSES)
        # The subscription doesn't name its payments; its invoices do. Ours is the latest paid.
        invoices = await self._call("GET", f"/invoices?subscription_id={subscription_id}", None)
        items = invoices.get("items")
        paid = [
            item for item in (items if isinstance(items, list) else [])
            if isinstance(item, dict) and item.get("status") == "paid"
            and isinstance(item.get("paid_at"), int)
        ]
        if not paid:
            return SubscriptionState(subscription_id, ended=False)
        latest = max(paid, key=lambda item: item["paid_at"])
        return _month(
            subscription, latest.get("payment_id"), latest.get("amount_paid"),
            latest.get("currency"),
        )

    async def cancel_subscription(self, subscription_id: str) -> None:
        _check_subscription_id(subscription_id)
        await self._call(
            "POST", f"/subscriptions/{subscription_id}/cancel", {"cancel_at_cycle_end": False}
        )

    def read_webhook(
        self, body: bytes, signature: str
    ) -> PaymentState | SubscriptionState | None:
        # Without a secret, anyone could forge a message: refuse everything (fail closed).
        if not self._webhook_secret:
            raise BadSignatureError("no webhook secret set")
        # Signed over the exact bytes received, so check before parsing.
        expected = hmac.new(self._webhook_secret.encode(), body, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected.encode(), signature.encode()):
            raise BadSignatureError("wrong signature")
        try:
            message = json.loads(body)
            event = message["event"]
            if event == PAID_EVENT:
                link = message["payload"]["payment_link"]["entity"]
                payment = message["payload"]["payment"]["entity"]
                return _state(link, payment["id"])
            if event == CHARGED_EVENT:
                subscription = message["payload"]["subscription"]["entity"]
                payment = message["payload"]["payment"]["entity"]
                return _month(
                    subscription, payment["id"], payment["amount"], payment["currency"]
                )
            if event in ENDED_EVENTS:
                subscription_id = message["payload"]["subscription"]["entity"]["id"]
                if not _SUBSCRIPTION_ID.fullmatch(subscription_id):
                    raise PaymentError("unreadable subscription")
                return SubscriptionState(subscription_id, ended=True)
            return None
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise PaymentError("unreadable webhook") from exc

    async def close(self) -> None:
        await self._client.aclose()

    async def _call(self, method: str, path: str, body: dict[str, Any] | None) -> dict[str, Any]:
        try:
            response = await self._client.request(method, path, json=body)
        except httpx.HTTPError as exc:  # timeout, connection refused, ...
            raise PaymentError("razorpay unreachable") from exc
        if response.status_code != 200:
            log.warning("razorpay refused", extra={"status": response.status_code})
            raise PaymentError(f"razorpay {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise PaymentError("unreadable reply") from exc
        if not isinstance(data, dict):
            raise PaymentError("unreadable reply")
        return data


def _page(data: dict[str, Any], id_pattern: re.Pattern[str]) -> PaymentLink:
    """The ID and address of a payment page Razorpay just made."""
    page_id, url = data.get("id"), data.get("short_url")
    if not isinstance(page_id, str) or not id_pattern.fullmatch(page_id):
        raise PaymentError("unreadable reply")
    # The founder's browser is sent to this address, so it must be HTTPS and fit the column.
    if not isinstance(url, str) or not url.startswith("https://") or len(url) > 500:
        raise PaymentError("unreadable reply")
    return PaymentLink(link_id=page_id, url=url)


def _check_subscription_id(subscription_id: str) -> None:
    if not _SUBSCRIPTION_ID.fullmatch(subscription_id):
        raise ValueError("Not a Razorpay subscription ID.")


def _month(
    subscription: dict[str, Any], payment_id: object, amount: object, currency: object
) -> SubscriptionState:
    """One paid month of a subscription, refusing anything malformed."""
    subscription_id, end = subscription.get("id"), subscription.get("current_end")
    if not isinstance(subscription_id, str) or not _SUBSCRIPTION_ID.fullmatch(subscription_id):
        raise PaymentError("unreadable subscription")
    if not isinstance(payment_id, str) or not _PAYMENT_ID.fullmatch(payment_id):
        raise PaymentError("unreadable payment")
    if type(amount) is not int or not isinstance(currency, str) or type(end) is not int:
        raise PaymentError("unreadable payment")
    try:
        paid_until = datetime.fromtimestamp(end, UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise PaymentError("unreadable subscription") from exc
    return SubscriptionState(
        subscription_id=subscription_id,
        ended=False,
        payment_id=payment_id,
        amount_paise=amount,
        currency=currency,
        paid_until=paid_until,
    )


def _state(link: dict[str, Any], payment_id: object) -> PaymentState:
    """Read one payment link object, refusing anything malformed."""
    link_id, order_id = link.get("id"), link.get("reference_id")
    amount, currency = link.get("amount_paid"), link.get("currency")
    if not isinstance(link_id, str) or not _LINK_ID.fullmatch(link_id):
        raise PaymentError("unreadable link")
    if not isinstance(order_id, str) or not isinstance(currency, str):
        raise PaymentError("unreadable link")
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise PaymentError("unreadable link")
    if payment_id is not None and (
        not isinstance(payment_id, str) or not _PAYMENT_ID.fullmatch(payment_id)
    ):
        raise PaymentError("unreadable payment")
    return PaymentState(
        link_id=link_id,
        order_id=order_id,
        amount_paise=amount,
        currency=currency,
        paid=link.get("status") == "paid" and payment_id is not None,
        payment_id=payment_id,
    )
