"""billing service: Pro monthly (autopay) and session tokens, with fakes only."""

import logging
from datetime import UTC, datetime, timedelta

import pytest

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.payments import GOOD_SIGNATURE, FakePaymentGateway
from app.core.config import Settings
from app.core.db import Databases, DuplicateRowError
from app.core.ports import PaymentError, PaymentState, SubscriptionState
from app.core.security import ApiError
from app.features.billing import service
from app.features.billing.models import ActivePlan, BuyInput, BuyTokensInput
from app.features.plans.service import TokenType, get_plan
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
NOW = datetime(2026, 12, 21, 9, 30, 15, tzinfo=UTC)
NOW_DB = datetime(2026, 12, 21, 9, 30, 15)
MONTH_END = datetime(2027, 1, 21, 9, 30, 15, tzinfo=UTC)
SID = "c" * 32
DEV = Settings(_env_file=None, app_env="development")
RUNNING = {"subscription_id": SID, "provider_id": "sub_1", "status": "active"}


def _sub(status="created", **changes):
    return {"subscription_id": SID, "user_id": "user_abc", "plan": "pro_monthly",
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

    def buy_pro(self, active=service.FREE, **data):
        data = BuyInput(plan="pro_monthly", **data)
        return service.buy_plan(self.databases, self.gateway, DEV, ME, active, data, now=NOW)

    def buy_tokens(self, token, quantity=1):
        data = BuyTokensInput(token=token, quantity=quantity)
        return service.buy_tokens(self.databases, self.gateway, DEV, ME, data, now=NOW)

    def webhook(self):
        return service.webhook(self.databases, self.gateway, b"{}", GOOD_SIGNATURE, now=NOW)

    def check(self):
        return service.check_order(self.databases, self.gateway, ME, SID, now=NOW)

    def months(self):
        return [c for c in self.alpha.calls if ":subscription_id)" in c.sql]

    def statuses(self):
        return [c.params["status"] for c in self.alpha.calls if "SET status = :status" in c.sql]


@pytest.fixture
def world() -> World:
    return World()


# --- turning autopay on -----------------------------------------------------------------------


async def test_the_first_buyer_registers_the_price_the_next_ones_reuse_it(world):
    out = await world.buy_pro(college_code="RVCE")
    assert world.gateway.plans_made == [("Disha Pro monthly", 299900)]
    assert world.gateway.subscribed == [
        {"plan": "plan_new", "months": 120, "expires_at": NOW + timedelta(minutes=30)}
    ]
    assert (out.payment_url, out.comes_back) == ("https://rzp.io/i/sub", False)
    assert world.gateway.created == []  # not a one-time payment

    # autopay, open page, insert, known price
    world.alpha.answers.extend([[], None, 1, {"provider_plan_id": "plan_old"}])
    await world.buy_pro()
    assert len(world.gateway.plans_made) == 1
    assert world.gateway.subscribed[1]["plan"] == "plan_old"


async def test_an_open_autopay_page_is_given_back(world):
    world.alpha.answers.extend([[], _sub()])
    out = await world.buy_pro()
    assert (out.order_id, out.payment_url) == (SID, "https://rzp.io/i/s")
    assert world.gateway.subscribed == []


@pytest.mark.parametrize("plan", ["starter", "pro_monthly", "pro_yearly"])
async def test_no_second_plan_while_autopay_runs(world, plan):
    # Even when replacing is confirmed: the founder would keep paying for both.
    world.alpha.answers.append([RUNNING])
    data = BuyInput(plan=plan, replace_current=True)
    with pytest.raises(ApiError) as error:
        await service.buy_plan(world.databases, world.gateway, DEV, ME, service.FREE, data, NOW)
    assert (error.value.status, error.value.code) == (409, "autopay_on")
    assert world.gateway.created == world.gateway.subscribed == []


async def test_provider_down_is_503(world):
    world.gateway.error = PaymentError("razorpay 500")
    with pytest.raises(ApiError) as error:
        await world.buy_pro()
    assert error.value.status == 503


# --- every paid month -------------------------------------------------------------------------


async def test_the_first_charge_starts_the_plan(world):
    world.gateway.subscription = _month()
    world.alpha.answers.append(_sub())
    await world.webhook()
    [month] = world.months()
    assert month.params["user_id"] == "user_abc"
    assert month.params["paid_at"] == NOW_DB
    assert month.params["plan_ends_at"] == datetime(2027, 1, 21, 9, 30, 15)
    assert month.params["amount_paise"] == 299900
    assert world.statuses() == ["active"]


async def test_the_next_charge_adds_a_month(world):
    world.gateway.subscription = _month(payment_id="pay_2")
    world.alpha.answers.append(_sub("active"))
    await world.webhook()
    assert len(world.months()) == 1
    assert world.statuses() == []  # already active


async def test_the_same_charge_twice_changes_nothing_after_cancelling(world):
    world.gateway.subscription = _month()
    world.alpha.answers.extend([_sub("ended"), DuplicateRowError("alpha")])
    await world.webhook()
    assert world.statuses() == []  # a late repeat must not switch autopay back on


async def test_a_half_saved_first_payment_is_finished_on_the_retry(world):
    world.gateway.subscription = _month()
    world.alpha.answers.extend([_sub("created"), DuplicateRowError("alpha")])
    await world.webhook()
    assert world.statuses() == ["active"]


@pytest.mark.parametrize("wrong", [{"amount_paise": 100}, {"currency": "USD"}])
async def test_a_wrong_charge_starts_nothing(world, wrong, caplog):
    world.gateway.subscription = _month(**wrong)
    world.alpha.answers.append(_sub())
    await world.webhook()
    assert world.months() == [] and world.statuses() == []
    assert "autopay charge does not match" in caplog.text


async def test_a_charge_for_a_removed_account_or_unknown_subscription_starts_nothing(world):
    world.gateway.subscription = _month()
    world.alpha.answers.extend([_sub(user_id=None), None])
    await world.webhook()
    await world.webhook()
    assert world.months() == []


async def test_the_end_of_autopay_is_noted(world):
    world.gateway.subscription = SubscriptionState("sub_1", ended=True)
    world.alpha.answers.append(_sub("active"))
    await world.webhook()
    assert world.statuses() == ["ended"] and world.months() == []


async def test_the_page_checks_autopay_with_the_provider(world):
    world.gateway.subscription = _month()
    paid = {"plan": "pro_monthly", "paid_at": NOW_DB,
            "plan_ends_at": datetime(2027, 1, 21, 9, 30, 15)}
    # not an order; the subscription; confirm: subscription, insert, status; again; the plan
    world.alpha.answers.extend([None, _sub(), _sub(), 1, 1, _sub("active"), paid])
    out = await world.check()
    assert (out.status, out.autopay, out.ends_at) == ("paid", True, MONTH_END)
    assert out.payment_url is None


async def test_autopay_not_allowed_yet_is_pending_with_the_page_to_open(world):
    world.gateway.subscription = SubscriptionState("sub_1", ended=False)
    world.alpha.answers.extend([None, _sub(), _sub(), _sub()])
    out = await world.check()
    assert (out.status, out.payment_url) == ("pending", "https://rzp.io/i/s")


async def test_someone_elses_subscription_is_404(world):
    world.alpha.answers.extend([None, None])
    with pytest.raises(ApiError) as error:
        await world.check()
    assert error.value.status == 404
    assert [c.params["user_id"] for c in world.alpha.calls] == ["user_abc", "user_abc"]
    assert world.gateway.asked == []


# --- turning it off ---------------------------------------------------------------------------


async def test_cancel_stops_the_charges(world):
    world.alpha.answers.append([RUNNING])
    await service.cancel_autopay(world.databases, world.gateway, ME, now=NOW)
    assert world.gateway.cancelled == ["sub_1"]
    assert world.statuses() == ["ended"]
    assert world.alpha.calls[0].params["user_id"] == "user_abc"


async def test_cancel_without_autopay_is_404(world):
    world.alpha.answers.append([{**RUNNING, "status": "created"}])
    with pytest.raises(ApiError) as error:
        await service.cancel_autopay(world.databases, world.gateway, ME, now=NOW)
    assert error.value.status == 404


async def test_a_failed_cancel_is_never_reported_as_done(world):
    world.alpha.answers.append([RUNNING])
    world.gateway.error = PaymentError("razorpay 500")
    world.gateway.subscription = SubscriptionState("sub_1", ended=False)
    with pytest.raises(ApiError) as error:
        await service.cancel_autopay(world.databases, world.gateway, ME, now=NOW)
    assert error.value.status == 503
    assert world.statuses() == []


async def test_cancel_works_when_it_was_stopped_in_the_upi_app(world):
    world.alpha.answers.append([RUNNING])
    world.gateway.error = PaymentError("razorpay 400")
    world.gateway.subscription = SubscriptionState("sub_1", ended=True)
    await service.cancel_autopay(world.databases, world.gateway, ME, now=NOW)
    assert world.statuses() == ["ended"]


async def test_deleting_an_account_stops_running_autopay_and_open_pages(world):
    world.alpha.answers.append(
        [RUNNING, {"subscription_id": "d" * 32, "provider_id": "sub_2", "status": "created"}]
    )
    await service.stop_autopay(world.databases, world.gateway, "user_abc", NOW)
    assert world.gateway.cancelled == ["sub_1", "sub_2"]


async def test_stop_autopay_needs_the_provider_only_when_there_is_something_to_stop(world):
    await service.stop_autopay(world.databases, None, "user_abc", NOW)
    world.alpha.answers.append([RUNNING])
    with pytest.raises(ApiError) as error:
        await service.stop_autopay(world.databases, None, "user_abc", NOW)
    assert error.value.status == 503


# --- tokens -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("token", "quantity", "amount_paise"),
    [("free_board", 1, 1900), ("free_board", 5, 8550), ("starter_board", 5, 22050),
     ("growth_board", 5, 26550), ("pro_board", 1, 7900), ("pro_board", 5, 35550)],
)
async def test_token_prices_to_the_paisa(world, token, quantity, amount_paise):
    await world.buy_tokens(token, quantity)
    assert world.gateway.created[0]["amount_paise"] == amount_paise
    [insert] = [c for c in world.alpha.calls if c.sql.startswith("INSERT")]
    assert (insert.params["tokens"], insert.params["amount_paise"]) == (quantity, amount_paise)


async def test_paid_tokens_are_valid_for_six_months(world):
    world.gateway.state = PaymentState("plink_1", SID, 22050, "INR", True, "pay_1")
    world.alpha.answers.append({
        "order_id": SID, "user_id": "user_abc", "plan": "starter", "tokens": 5,
        "amount_paise": 22050, "status": "created", "link_id": "plink_1",
        "link_url": "https://rzp.io/i/1", "paid_at": None, "plan_ends_at": None,
    })
    await world.webhook()
    assert world.alpha.calls[-1].params["plan_ends_at"] == datetime(2027, 6, 21, 9, 30, 15)


async def test_production_sells_no_tokens_for_boards_that_cant_run(world, monkeypatch):
    def no_approved_model(plan):
        raise RuntimeError("no approved model for this plan")

    monkeypatch.setattr(service.agents, "model_for", no_approved_model)
    live = Settings(_env_file=None, app_env="production", daily_spend_limit_usd=5)
    data = BuyTokensInput(token="pro_board")  # noqa: S106 (a token type, not a password)
    with pytest.raises(ApiError) as error:
        await service.buy_tokens(world.databases, world.gateway, live, ME, data, now=NOW)
    assert error.value.status == 503


async def test_take_token_tries_again_when_another_request_took_the_last_one(world):
    world.alpha.answers.extend([{"order_id": "a" * 32}, 0, {"order_id": "b" * 32}, 1])
    order_id = await service.take_token(world.alpha, "user_abc", TokenType.STARTER_BOARD, NOW)
    assert order_id == "b" * 32
    assert "tokens_used < tokens" in world.alpha.calls[1].sql


async def test_my_plan_shows_tokens_and_autopay(world):
    pro = ActivePlan(plan=get_plan("pro_monthly"), started_at=NOW, ends_at=MONTH_END)
    world.alpha.answers.extend([
        [RUNNING],
        [{"plan": "growth", "tokens_left": 4, "first_ends_at": datetime(2027, 6, 21)}],
    ])
    out = await service.my_plan(world.databases, ME, pro, True, DEV, now=NOW)
    assert out.autopay and out.ends_at == MONTH_END
    [left] = out.tokens
    assert (left.token, left.left) == ("growth_board", 4)
    assert left.first_ends_at == datetime(2027, 6, 21, tzinfo=UTC)


async def test_autopay_logs_hold_no_person_or_payment_id(world, caplog):
    caplog.set_level(logging.INFO)
    await world.buy_pro()
    world.gateway.subscription = _month()
    world.alpha.answers.append(_sub())
    await world.webhook()
    everything = caplog.text + str([record.__dict__ for record in caplog.records])
    assert "autopay month received" in everything
    for secret in ("user_abc", "pay_1", "sub_1", "rzp.io"):
        assert secret not in everything
