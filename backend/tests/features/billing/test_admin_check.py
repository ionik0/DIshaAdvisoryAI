"""billing.admin_check_payment: an admin's "Check with Razorpay", with fakes only.

It must only record a payment Razorpay confirms and that matches the order (the same _confirm and
_confirm_month as the webhook), never start a plan by hand, and only touch this founder's orders.
"""

from datetime import UTC, datetime

import pytest

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.payments import FakePaymentGateway
from app.core.db import Databases, DuplicateRowError
from app.core.ports import PaymentError, PaymentState, SubscriptionState
from app.core.security import ApiError
from app.features.billing import service

pytestmark = pytest.mark.anyio

FOUNDER = "user_abc"
NOW = datetime(2026, 12, 21, 9, 30, 15, tzinfo=UTC)
NOW_DB = datetime(2026, 12, 21, 9, 30, 15)
ENDS_DB = datetime(2027, 3, 21, 9, 30, 15)
MONTH_END = datetime(2027, 1, 21, 9, 30, 15, tzinfo=UTC)
OID = "a" * 32
SID = "c" * 32


def _order(status="created", **changes):
    return {
        "order_id": OID, "user_id": FOUNDER, "plan": "starter", "tokens": 0,
        "amount_paise": 29900, "status": status, "link_id": "plink_1",
        "link_url": "https://rzp.io/i/1", "paid_at": NOW_DB if status == "paid" else None,
        "plan_ends_at": ENDS_DB if status == "paid" else None, **changes,
    }


def _paid_link(**changes) -> PaymentState:
    values = {"link_id": "plink_1", "order_id": OID, "amount_paise": 29900, "currency": "INR",
              "paid": True, "payment_id": "pay_1", **changes}
    return PaymentState(**values)


def _sub(status="created", **changes):
    return {"subscription_id": SID, "user_id": FOUNDER, "plan": "pro_monthly",
            "amount_paise": 299900, "college_code": None, "status": status,
            "provider_id": "sub_1", "link_url": "https://rzp.io/i/s", **changes}


def _month(**changes) -> SubscriptionState:
    values = {"subscription_id": "sub_1", "ended": False, "payment_id": "pay_1",
              "amount_paise": 299900, "currency": "INR", "paid_until": MONTH_END, **changes}
    return SubscriptionState(**values)


class World:
    def __init__(self):
        self.alpha = FakeDatabase()
        self.databases = Databases({"alpha": self.alpha})
        self.gateway = FakePaymentGateway()

    def check(self, order_id=OID):
        return service.admin_check_payment(self.databases, self.gateway, FOUNDER, order_id,
                                           now=NOW)

    def started(self):
        return [c for c in self.alpha.calls if "SET status = 'paid'" in c.sql]

    def months(self):
        return [c for c in self.alpha.calls if ":subscription_id)" in c.sql]


@pytest.fixture
def world() -> World:
    return World()


# --- one-time orders (plans and tokens) ---------------------------------------------------------


async def test_a_payment_razorpay_has_starts_the_plan(world):
    world.gateway.state = _paid_link()
    # the order; _confirm reads it again; mark paid; read it back
    world.alpha.answers.extend([_order(), _order(), 1, _order("paid")])
    out = await world.check()
    assert (out.outcome, out.autopay, out.order_id) == ("now_paid", False, OID)
    assert out.plan_ends_at == ENDS_DB.replace(tzinfo=UTC)
    assert world.gateway.asked == ["plink_1"]
    assert len(world.started()) == 1
    # Only this founder's order is read.
    assert world.alpha.calls[0].params == {"order_id": OID, "user_id": FOUNDER}


async def test_not_paid_at_razorpay_changes_nothing(world):
    world.gateway.state = _paid_link(paid=False, payment_id=None)
    world.alpha.answers.append(_order())
    out = await world.check()
    assert (out.outcome, out.plan_ends_at) == ("not_paid", None)
    assert world.started() == []


@pytest.mark.parametrize(
    "wrong", [{"amount_paise": 100}, {"currency": "USD"}, {"link_id": "plink_2"}]
)
async def test_a_payment_that_does_not_match_is_shown_and_starts_nothing(world, wrong, caplog):
    world.gateway.state = _paid_link(**wrong)
    world.alpha.answers.extend([_order(), _order()])
    out = await world.check()
    assert (out.outcome, out.plan_ends_at) == ("does_not_match", None)
    assert world.started() == []
    assert "payment does not match its order" in caplog.text


async def test_a_payment_used_for_another_order_does_not_match(world):
    world.gateway.state = _paid_link()
    world.alpha.answers.extend([_order(), _order(), DuplicateRowError("alpha")])
    assert (await world.check()).outcome == "does_not_match"


async def test_recorded_by_another_call_a_moment_ago_is_already_paid(world):
    world.gateway.state = _paid_link()
    world.alpha.answers.extend([_order(), _order(), 0])  # mark paid changed no row
    assert (await world.check()).outcome == "already_paid"


async def test_a_paid_order_needs_no_question_to_razorpay(world):
    world.alpha.answers.append(_order("paid"))
    out = await world.check()
    assert (out.outcome, out.plan_ends_at) == ("already_paid", ENDS_DB.replace(tzinfo=UTC))
    assert world.gateway.asked == []


async def test_an_order_without_a_payment_page_is_not_paid(world):
    world.alpha.answers.append(_order(link_id=None))
    assert (await world.check()).outcome == "not_paid"
    assert world.gateway.asked == []


async def test_razorpay_down_is_503(world):
    world.gateway.error = PaymentError("timeout")
    world.alpha.answers.append(_order())
    with pytest.raises(ApiError) as error:
        await world.check()
    assert (error.value.status, error.value.code) == (503, "payments_unavailable")
    assert world.started() == []


async def test_another_founders_order_is_404(world):
    world.alpha.answers.extend([None, None])  # not this founder's order, nor autopay setup
    with pytest.raises(ApiError) as error:
        await world.check()
    assert error.value.status == 404
    assert [c.params["user_id"] for c in world.alpha.calls] == [FOUNDER, FOUNDER]
    assert world.gateway.asked == []


# --- autopay setups (Pro monthly) ---------------------------------------------------------------


async def test_a_missed_first_autopay_month_is_recorded(world):
    world.gateway.subscription = _month()
    paid = {"plan": "pro_monthly", "paid_at": NOW_DB,
            "plan_ends_at": datetime(2027, 1, 21, 9, 30, 15)}
    # not an order; the setup; _confirm_month reads it; add month; status active; the plan now
    world.alpha.answers.extend([None, _sub(), _sub(), 1, 1, paid])
    out = await world.check(SID)
    assert (out.outcome, out.autopay, out.plan_ends_at) == ("now_paid", True, MONTH_END)
    assert len(world.months()) == 1
    assert world.gateway.asked == ["sub_1"]


async def test_a_half_saved_first_month_is_finished(world):
    world.gateway.subscription = _month()
    paid = {"plan": "pro_monthly", "paid_at": NOW_DB,
            "plan_ends_at": datetime(2027, 1, 21, 9, 30, 15)}
    # The month was saved before (insert is a duplicate), but the setup was left "created".
    world.alpha.answers.extend([None, _sub(), _sub(), DuplicateRowError("alpha"), 1, paid])
    assert (await world.check(SID)).outcome == "now_paid"


async def test_a_month_we_have_is_already_paid(world):
    world.gateway.subscription = _month()
    paid = {"plan": "pro_monthly", "paid_at": NOW_DB,
            "plan_ends_at": datetime(2027, 1, 21, 9, 30, 15)}
    world.alpha.answers.extend([None, _sub("active"), _sub("active"), DuplicateRowError("alpha"),
                                paid])
    assert (await world.check(SID)).outcome == "already_paid"


async def test_autopay_not_paid_yet(world):
    world.gateway.subscription = SubscriptionState("sub_1", ended=False)
    world.alpha.answers.extend([None, _sub(), _sub()])
    out = await world.check(SID)
    assert (out.outcome, out.plan_ends_at) == ("not_paid", None)
    assert world.months() == []


async def test_an_autopay_charge_that_does_not_match(world, caplog):
    world.gateway.subscription = _month(amount_paise=100)
    world.alpha.answers.extend([None, _sub(), _sub()])
    assert (await world.check(SID)).outcome == "does_not_match"
    assert world.months() == []
    assert "autopay charge does not match" in caplog.text


async def test_an_ended_setup_is_not_asked_about(world):
    world.alpha.answers.extend([None, _sub("ended")])
    assert (await world.check(SID)).outcome == "ended"
    assert world.gateway.asked == []


async def test_a_setup_razorpay_ended_is_noted(world):
    world.gateway.subscription = SubscriptionState("sub_1", ended=True)
    world.alpha.answers.extend([None, _sub("active"), _sub("active")])
    assert (await world.check(SID)).outcome == "ended"
    assert [c.params["status"] for c in world.alpha.calls if "SET status = :status" in c.sql] \
        == ["ended"]


async def test_a_setup_without_a_razorpay_page_is_not_paid(world):
    world.alpha.answers.extend([None, _sub(provider_id=None)])
    assert (await world.check(SID)).outcome == "not_paid"
    assert world.gateway.asked == []
