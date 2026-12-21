"""The Razorpay adapter against httpx's mock transport: no network, no real key. The replies
follow the examples in Razorpay's docs."""

import base64
import hashlib
import hmac
import json
from datetime import UTC, datetime

import httpx
import pytest

from app.adapters.razorpay.payments import RazorpayGateway
from app.core import container
from app.core.config import Settings
from app.core.ports import BadSignatureError, PaymentError

API = "https://api.razorpay.test/v1"
OID = "a" * 32
EXPIRES = datetime(2026, 12, 21, 10, 0, tzinfo=UTC)
SECRET = "whsec_test"  # noqa: S105 (made up for this test)
PAID_LINK = {
    "id": "plink_KBnb7I424Rc1R9", "reference_id": OID, "amount": 29900, "amount_paid": 29900,
    "currency": "INR", "status": "paid",
    "payments": [{"amount": 29900, "method": "upi", "payment_id": "pay_KBnebtRrhTEatJ",
                  "status": "captured"}],
}


def _gateway(handler, webhook_secret=SECRET):
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url=API, auth=("rzp_test_x", "s3cret")
    )
    return RazorpayGateway("rzp_test_x", "s3cret", webhook_secret, API, 5, client)


def _create(gateway):
    return gateway.create_link(OID, 29900, "Disha Starter plan", "https://x.test/paid", EXPIRES)


@pytest.mark.anyio
async def test_create_link():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json={"id": "plink_1", "short_url": "https://rzp.io/i/1"})

    link = await _create(_gateway(handler))

    assert (link.link_id, link.url) == ("plink_1", "https://rzp.io/i/1")
    [request] = seen
    assert (request.method, request.url.path) == ("POST", "/v1/payment_links")
    basic = base64.b64encode(b"rzp_test_x:s3cret").decode()
    assert request.headers["authorization"] == f"Basic {basic}"
    body = json.loads(request.content)
    assert (body["amount"], body["currency"], body["reference_id"]) == (29900, "INR", OID)
    assert body["accept_partial"] is False
    assert body["expire_by"] == int(EXPIRES.timestamp())
    assert (body["callback_url"], body["callback_method"]) == ("https://x.test/paid", "get")


@pytest.mark.anyio
@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(500),
        httpx.Response(401, json={"error": {"description": "secret detail"}}),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"id": "../x", "short_url": "https://rzp.io/i/1"}),
        httpx.Response(200, json={"id": "plink_1", "short_url": "http://rzp.io/i/1"}),
        httpx.Response(200, json={"id": "plink_1", "short_url": "javascript:alert(1)"}),
    ],
)
async def test_bad_replies_are_payment_errors(reply, caplog):
    with pytest.raises(PaymentError):
        await _create(_gateway(lambda request: reply))
    assert "secret detail" not in caplog.text and "s3cret" not in caplog.text


@pytest.mark.anyio
async def test_network_problem_is_a_payment_error():
    def handler(request):
        raise httpx.ConnectTimeout("slow")

    with pytest.raises(PaymentError):
        await _create(_gateway(handler))


@pytest.mark.anyio
async def test_get_link_paid_and_not_paid():
    state = await _gateway(lambda r: httpx.Response(200, json=PAID_LINK)).get_link("plink_1")
    assert (state.paid, state.payment_id, state.order_id) == (True, "pay_KBnebtRrhTEatJ", OID)
    assert (state.amount_paise, state.currency) == (29900, "INR")

    unpaid = {**PAID_LINK, "status": "created", "amount_paid": 0, "payments": None}
    state = await _gateway(lambda r: httpx.Response(200, json=unpaid)).get_link("plink_1")
    assert (state.paid, state.payment_id) == (False, None)


@pytest.mark.anyio
@pytest.mark.parametrize("bad", ["", "plink_", "plink_1/../orders", "pay_1", "plink_1?x=1"])
async def test_anything_but_a_link_id_never_reaches_the_url(bad):
    def handler(request):
        raise AssertionError("no call expected")

    with pytest.raises(ValueError):
        await _gateway(handler).get_link(bad)


# --- webhook ----------------------------------------------------------------------------------


def _message(event="payment_link.paid", link=None) -> bytes:
    entity = {k: v for k, v in PAID_LINK.items() if k != "payments"}
    return json.dumps({
        "entity": "event", "event": event,
        "payload": {"payment_link": {"entity": link or entity},
                    "payment": {"entity": {"id": "pay_KBnebtRrhTEatJ", "status": "captured"}}},
    }).encode()


def _sign(body: bytes, secret=SECRET) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


@pytest.fixture
def gateway():
    return _gateway(lambda request: httpx.Response(500))


def test_signed_message_is_read(gateway):
    body = _message()
    state = gateway.read_webhook(body, _sign(body))
    assert (state.paid, state.order_id, state.amount_paise) == (True, OID, 29900)


def test_changed_or_unsigned_messages_are_refused(gateway):
    body = _message()
    changed = body.replace(b"29900", b"00100")
    for message, signature in [
        (changed, _sign(body)), (body, _sign(body, "other")), (body, ""), (body, "é")
    ]:
        with pytest.raises(BadSignatureError):
            gateway.read_webhook(message, signature)


def test_without_a_webhook_secret_everything_is_refused():
    body = _message()
    gateway = _gateway(lambda request: httpx.Response(500), webhook_secret="")
    with pytest.raises(BadSignatureError):
        gateway.read_webhook(body, _sign(body, ""))


def test_other_events_are_ignored_and_broken_ones_refused(gateway):
    other = _message(event="payment_link.expired")
    assert gateway.read_webhook(other, _sign(other)) is None
    for body in (b"not json", b"[]", b"{}", _message(link={"id": "plink_1"})):
        with pytest.raises(PaymentError):
            gateway.read_webhook(body, _sign(body))


# --- settings ---------------------------------------------------------------------------------

TEST_KEYS = {"razorpay_key_id": "rzp_test_x", "razorpay_key_secret": "s"}
LIVE_KEYS = {"razorpay_key_id": "rzp_live_x", "razorpay_key_secret": "s",
             "razorpay_webhook_secret": "w", "app_url": "https://disha.example"}


@pytest.mark.parametrize(
    ("env", "values"),
    [
        ("development", {"razorpay_key_id": "rzp_test_x"}),  # no secret
        ("development", {"razorpay_key_secret": "s"}),  # no key ID
        ("development", LIVE_KEYS),  # real money on a developer's PC
        ("production", {**LIVE_KEYS, "razorpay_key_id": "rzp_test_x"}),  # free plans for anyone
        ("production", {**LIVE_KEYS, "razorpay_webhook_secret": ""}),
        ("production", {**LIVE_KEYS, "app_url": "http://disha.example"}),
        ("development", {**TEST_KEYS, "razorpay_api_url": "http://api.razorpay.com/v1"}),
    ],
)
def test_unsafe_payment_settings_stop_startup(env, values):
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env=env, **values)


@pytest.mark.anyio
async def test_gateway_is_built_only_with_keys():
    assert container.build_payment_gateway(Settings(_env_file=None, app_env="development")) is None
    for env, keys in (("development", TEST_KEYS), ("production", LIVE_KEYS)):
        gateway = container.build_payment_gateway(Settings(_env_file=None, app_env=env, **keys))
        assert isinstance(gateway, RazorpayGateway)
        await gateway.close()


def test_only_https():
    with pytest.raises(ValueError):
        RazorpayGateway("k", "s", "w", "http://api.razorpay.com/v1", 5)


# --- autopay ----------------------------------------------------------------------------------

END = int(datetime(2027, 1, 21, tzinfo=UTC).timestamp())
SUBSCRIPTION = {"id": "sub_DEX6xcJ1HSW4CR", "status": "active", "current_end": END}


def _invoice(payment_id, paid_at, status="paid"):
    return {"status": status, "payment_id": payment_id, "paid_at": paid_at,
            "amount_paid": 299900, "currency": "INR"}


@pytest.mark.anyio
async def test_create_monthly_plan_and_subscription():
    seen = []

    def handler(request):
        seen.append((request.url.path, json.loads(request.content)))
        if request.url.path == "/v1/plans":
            return httpx.Response(200, json={"id": "plan_00000000000001"})
        return httpx.Response(200, json={"id": "sub_1", "short_url": "https://rzp.io/i/s"})

    gateway = _gateway(handler)
    plan_id = await gateway.create_monthly_plan("Disha Pro monthly", 299900)
    page = await gateway.create_subscription(plan_id, 120, EXPIRES)

    assert (page.link_id, page.url) == ("sub_1", "https://rzp.io/i/s")
    assert seen[0] == ("/v1/plans", {
        "period": "monthly", "interval": 1,
        "item": {"name": "Disha Pro monthly", "amount": 299900, "currency": "INR"},
    })
    path, body = seen[1]
    assert path == "/v1/subscriptions"
    assert (body["plan_id"], body["total_count"]) == (plan_id, 120)
    assert "start_at" not in body  # the first month is charged at once


@pytest.mark.anyio
async def test_get_subscription_reports_the_latest_paid_month():
    invoices = {"items": [_invoice("pay_1", 100), _invoice("pay_2", 200),
                          _invoice(None, None, "issued")]}

    def handler(request):
        if request.url.path == "/v1/invoices":
            assert request.url.params["subscription_id"] == "sub_DEX6xcJ1HSW4CR"
            return httpx.Response(200, json=invoices)
        return httpx.Response(200, json=SUBSCRIPTION)

    state = await _gateway(handler).get_subscription("sub_DEX6xcJ1HSW4CR")
    assert (state.payment_id, state.amount_paise, state.ended) == ("pay_2", 299900, False)
    assert state.paid_until == datetime(2027, 1, 21, tzinfo=UTC)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("status", "ended"),
    [("created", False), ("authenticated", False), ("pending", False), ("halted", True),
     ("cancelled", True), ("completed", True), ("expired", True)],
)
async def test_a_subscription_that_is_not_active_reports_no_payment(status, ended):
    reply = {**SUBSCRIPTION, "status": status}
    state = await _gateway(lambda r: httpx.Response(200, json=reply)).get_subscription("sub_1")
    assert (state.ended, state.payment_id) == (ended, None)


@pytest.mark.anyio
async def test_cancel_subscription_stops_at_once():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"id": "sub_1", "status": "cancelled"})

    await _gateway(handler).cancel_subscription("sub_1")
    assert seen == [
        ("POST", "/v1/subscriptions/sub_1/cancel", {"cancel_at_cycle_end": False})
    ]


@pytest.mark.anyio
@pytest.mark.parametrize("bad", ["", "sub_", "sub_1/../plans", "sub_1?x=1", "plink_1"])
async def test_anything_but_a_subscription_id_never_reaches_the_url(bad):
    def handler(request):
        raise AssertionError("no call expected")

    for call in (_gateway(handler).get_subscription, _gateway(handler).cancel_subscription):
        with pytest.raises(ValueError):
            await call(bad)


def _subscription_message(event, subscription=None, payment=None) -> bytes:
    payload = {"subscription": {"entity": subscription or SUBSCRIPTION}}
    if event == "subscription.charged":
        payload["payment"] = {"entity": payment or {
            "id": "pay_DEXFWroJ6LikKT", "amount": 299900, "currency": "INR"}}
    return json.dumps({"entity": "event", "event": event, "payload": payload}).encode()


def test_autopay_messages(gateway):
    charged = _subscription_message("subscription.charged")
    state = gateway.read_webhook(charged, _sign(charged))
    assert (state.payment_id, state.amount_paise) == ("pay_DEXFWroJ6LikKT", 299900)

    for event in ("cancelled", "completed", "halted"):
        body = _subscription_message(f"subscription.{event}")
        assert gateway.read_webhook(body, _sign(body)).ended
    for event in ("activated", "pending", "paused"):
        body = _subscription_message(f"subscription.{event}")
        assert gateway.read_webhook(body, _sign(body)) is None


def test_broken_autopay_messages_are_refused(gateway):
    good = {"id": "pay_1", "amount": 299900, "currency": "INR"}
    for body in (
        _subscription_message("subscription.charged", {"id": "sub_1"}),  # no end date
        _subscription_message("subscription.charged", {**SUBSCRIPTION, "current_end": 10**20}),
        _subscription_message("subscription.charged", payment={**good, "id": "x"}),
        _subscription_message("subscription.charged", payment={**good, "amount": "299900"}),
        _subscription_message("subscription.cancelled", {"id": "../x"}),
    ):
        with pytest.raises(PaymentError):
            gateway.read_webhook(body, _sign(body))
