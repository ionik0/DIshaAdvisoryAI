"""billing service: buying a plan and confirming a payment, with fakes only."""

import logging
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import SecretStr

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.payments import GOOD_SIGNATURE, FakePaymentGateway
from app.core.config import Settings
from app.core.db import Databases, DuplicateRowError
from app.core.ports import PaymentError, PaymentState
from app.core.security import ApiError
from app.features.billing import service
from app.features.billing.models import ActivePlan, BuyInput
from app.features.plans.service import get_plan
from app.features.users.service import CurrentUser

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
NOW = datetime(2026, 12, 21, 9, 30, 15, 999, tzinfo=UTC)
NOW_DB = datetime(2026, 12, 21, 9, 30, 15)
OID = "a" * 32
DEV = Settings(_env_file=None, app_env="development")


def _row(status="created", **changes):
    return {
        "order_id": OID, "user_id": "user_abc", "plan": "starter", "tokens": 0,
        "amount_paise": 29900,
        "status": status, "link_id": "plink_1", "link_url": "https://rzp.io/i/1",
        "paid_at": NOW_DB if status == "paid" else None,
        "plan_ends_at": datetime(2027, 3, 21, 9, 30, 15) if status == "paid" else None, **changes,
    }


def _state(**changes) -> PaymentState:
    values = {"link_id": "plink_1", "order_id": OID, "amount_paise": 29900, "currency": "INR",
              "paid": True, "payment_id": "pay_1", **changes}
    return PaymentState(**values)


class World:
    def __init__(self):
        self.alpha = FakeDatabase()
        self.databases = Databases({"alpha": self.alpha})
        self.gateway = FakePaymentGateway()

    def buy(self, active=service.FREE, settings=DEV, **data):
        data = BuyInput(**{"plan": "starter", **data})
        return service.buy_plan(
            self.databases, self.gateway, settings, ME, active, data, now=NOW
        )

    def check(self):
        return service.check_order(self.databases, self.gateway, ME, OID, now=NOW)

    def webhook(self, signature=GOOD_SIGNATURE):
        return service.webhook(self.databases, self.gateway, b"{}", signature, now=NOW)

    def started(self):
        return [c for c in self.alpha.calls if "SET status = 'paid'" in c.sql]


@pytest.fixture
def world() -> World:
    return World()


# --- how long a plan runs ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("plan", "start", "end"),
    [
        ("starter", (2026, 12, 21), (2027, 3, 21)),
        ("starter", (2026, 11, 30), (2027, 2, 28)),  # no 30 February: the last day
        ("growth", (2026, 12, 21), (2027, 4, 5)),  # 3 months + 15 days
        ("pro_yearly", (2026, 12, 21), (2028, 1, 21)),  # 12 months + 1 free
    ],
)
def test_plan_end(plan, start, end):
    assert service.plan_end(get_plan(plan), datetime(*start, tzinfo=UTC)) == datetime(
        *end, tzinfo=UTC
    )


# --- the current plan -------------------------------------------------------------------------


async def test_free_without_a_paid_order(world):
    assert await service.get_active(world.databases, "user_abc", NOW) == service.FREE
    [call] = world.alpha.calls
    assert call.params == {
        "user_id": "user_abc", "now": NOW_DB, "grace_after": NOW_DB - timedelta(days=4)
    }
    assert "o.plan_ends_at > :now" in call.sql  # an ended plan is not found
    assert "o.tokens = 0" in call.sql  # buying tokens doesn't change the plan
    assert "s.status = 'active'" in call.sql  # the extra days are only for running autopay


async def test_the_paid_plan_is_active_with_utc_times(world):
    world.alpha.answers.append(
        {"plan": "growth", "paid_at": NOW_DB, "plan_ends_at": datetime(2027, 4, 5, 9, 30, 15)}
    )
    active = await service.get_active(world.databases, "user_abc", NOW)
    assert active.plan.id == "growth"
    assert active.started_at == datetime(2026, 12, 21, 9, 30, 15, tzinfo=UTC)


# --- buying -----------------------------------------------------------------------------------


async def test_buy_uses_the_servers_price_and_saves_the_order_first(world):
    out = await world.buy(college_code="RVCE")

    insert, update = [c for c in world.alpha.calls if c.method == "execute"]
    assert insert.sql.startswith("INSERT INTO plan_orders")
    assert (insert.params["amount_paise"], insert.params["college_code"]) == (29900, "RVCE")
    assert insert.params["user_id"] == "user_abc"
    [link] = world.gateway.created
    assert link["amount_paise"] == 29900
    assert link["order_id"] == out.order_id == insert.params["order_id"]
    assert link["return_url"] == f"http://localhost:3000/plans/paid/{out.order_id}"
    assert link["expires_at"] == NOW + timedelta(minutes=30)
    assert update.params["link_id"] == "plink_new"
    assert out.payment_url == "https://rzp.io/i/new"


async def test_buying_again_gives_the_same_page_back(world):
    world.alpha.answers.extend([[], _row()])  # no autopay; an open order
    out = await world.buy()
    assert (out.order_id, out.payment_url) == (OID, "https://rzp.io/i/1")
    assert world.gateway.created == []
    assert not any(c.method == "execute" for c in world.alpha.calls)


@pytest.mark.parametrize(
    ("plan", "amount_paise"),
    [("starter", 29900), ("growth", 59900), ("pro_yearly", 2999900)],
)
async def test_plans_paid_once(world, plan, amount_paise):
    out = await world.buy(plan=plan)
    assert world.gateway.created[0]["amount_paise"] == amount_paise
    assert out.comes_back and world.gateway.subscribed == []


async def test_free_is_not_for_sale(world):
    with pytest.raises(ApiError) as error:
        await world.buy(plan="free")
    assert (error.value.status, error.value.code) == (409, "not_on_sale")
    assert world.alpha.calls == [] and world.gateway.created == []


async def test_replacing_a_running_plan_must_be_said(world):
    running = ActivePlan(plan=get_plan("starter"), started_at=NOW, ends_at=NOW + timedelta(days=9))
    with pytest.raises(ApiError) as error:
        await world.buy(active=running, plan="growth")
    assert (error.value.status, error.value.code) == (409, "plan_active")
    assert world.gateway.created == []

    await world.buy(active=running, plan="growth", replace_current=True)
    assert world.gateway.created[0]["amount_paise"] == 59900


async def test_provider_down_is_503_and_no_page_is_saved(world):
    world.gateway.error = PaymentError("razorpay 500")
    with pytest.raises(ApiError) as error:
        await world.buy()
    assert (error.value.status, error.value.code) == (503, "payments_unavailable")
    assert not any(c.sql.startswith("UPDATE") for c in world.alpha.calls)


def _production(**changes) -> Settings:
    return Settings(_env_file=None, app_env="production", **changes)


def _no_approved_model(plan):
    raise RuntimeError("no approved model for this plan")


async def test_real_money_is_refused_while_the_plans_models_are_not_ready(world, monkeypatch):
    # A plan with no approved model must not be sold, even with paid models switched on.
    monkeypatch.setattr(service.agents, "model_for", _no_approved_model)
    with pytest.raises(ApiError) as error:
        await world.buy(settings=_production(daily_spend_limit_usd=5))
    assert (error.value.status, error.value.code) == (503, "payments_unavailable")
    assert world.gateway.created == []


async def test_real_money_is_refused_while_paid_models_are_switched_off(world, monkeypatch):
    monkeypatch.setattr(service.agents, "model_for", lambda plan: "some-model")
    with pytest.raises(ApiError):
        await world.buy(settings=_production(daily_spend_limit_usd=0))
    await world.buy(settings=_production(daily_spend_limit_usd=5))  # both ready: sold


async def test_real_money_is_refused_while_bedrock_is_not_set_up(world, monkeypatch):
    # Startup already refuses this mix; model_copy skips that check, to prove billing also
    # refuses on its own (never take money for a board that can't run).
    monkeypatch.setattr(service.agents, "model_for", lambda plan: "in.some-model")
    no_bedrock = _production(daily_spend_limit_usd=5).model_copy(
        update={"bedrock_api_key": SecretStr("")}
    )
    with pytest.raises(ApiError) as error:
        await world.buy(settings=no_bedrock)
    assert (error.value.status, error.value.code) == (503, "payments_unavailable")
    assert world.gateway.created == []
    # The Free board still sells its tokens: it runs on Groq, not Bedrock.
    mine = await service.my_plan(world.databases, ME, service.FREE, True, no_bedrock, now=NOW)
    assert (mine.on_sale, mine.tokens_on_sale) == ([], ["free_board"])


async def test_my_plan_lists_what_can_be_bought(world):
    async def mine(payments_on, settings):
        return await service.my_plan(
            world.databases, ME, service.FREE, payments_on, settings, now=NOW
        )

    everything = await mine(True, DEV)
    assert everything.on_sale == ["starter", "growth", "pro_monthly", "pro_yearly"]
    assert everything.tokens_on_sale == [
        "free_board", "starter_board", "growth_board", "pro_board"
    ]
    nothing = await mine(False, DEV)  # no Razorpay keys
    assert nothing.on_sale == nothing.tokens_on_sale == []
    # Production with paid models switched off (spend limit 0): only what runs on the free models.
    live = await mine(True, _production())
    assert (live.on_sale, live.tokens_on_sale) == ([], ["free_board"])


# --- confirming a payment ---------------------------------------------------------------------


async def test_a_signed_message_starts_the_plan(world):
    world.gateway.state = _state()
    world.alpha.answers.append(_row())
    await world.webhook()
    [call] = world.started()
    assert "AND status = 'created'" in call.sql
    assert call.params == {
        "order_id": OID, "payment_id": "pay_1", "paid_at": NOW_DB,
        "plan_ends_at": datetime(2027, 3, 21, 9, 30, 15),
    }


async def test_a_forged_message_is_refused(world):
    world.gateway.state = _state()
    with pytest.raises(ApiError) as error:
        await world.webhook(signature="forged")
    assert (error.value.status, error.value.code) == (400, "bad_webhook")
    assert world.alpha.calls == []


async def test_the_same_payment_twice_starts_the_plan_once(world):
    world.gateway.state = _state()
    world.alpha.answers.append(_row("paid"))
    await world.webhook()
    assert world.started() == []


@pytest.mark.parametrize(
    "wrong", [{"amount_paise": 100}, {"currency": "USD"}, {"link_id": "plink_2"}]
)
async def test_a_payment_that_does_not_match_the_order_starts_nothing(world, wrong, caplog):
    world.gateway.state = _state(**wrong)
    world.alpha.answers.append(_row())
    await world.webhook()
    assert world.started() == []
    assert "payment does not match its order" in caplog.text


async def test_unknown_order_and_unpaid_link_start_nothing(world):
    world.gateway.state = _state()
    world.alpha.answers.append(None)
    await world.webhook()
    world.gateway.state = _state(paid=False, payment_id=None)
    await world.webhook()
    assert world.started() == []


async def test_a_payment_already_used_for_another_order_is_logged_not_raised(world, caplog):
    world.gateway.state = _state()
    world.alpha.answers.extend([_row(), DuplicateRowError("alpha")])
    await world.webhook()
    assert "payment used twice" in caplog.text


async def test_the_page_asks_the_provider_when_no_message_came(world):
    world.gateway.state = _state()
    world.alpha.answers.extend([_row(), _row(), 1, _row("paid")])
    out = await world.check()
    assert world.gateway.asked == ["plink_1"]
    assert (out.status, out.plan) == ("paid", "starter")
    assert out.ends_at == datetime(2027, 3, 21, 9, 30, 15, tzinfo=UTC)
    assert len(world.started()) == 1


async def test_not_paid_yet_is_pending(world):
    world.gateway.state = _state(paid=False, payment_id=None)
    world.alpha.answers.append(_row())
    assert (await world.check()).status == "pending"
    assert world.started() == []


async def test_a_paid_order_needs_no_question_to_the_provider(world):
    world.alpha.answers.append(_row("paid"))
    assert (await world.check()).status == "paid"
    assert world.gateway.asked == []


async def test_someone_elses_order_is_404(world):
    world.alpha.answers.append(None)
    with pytest.raises(ApiError) as error:
        await world.check()
    assert error.value.status == 404
    assert world.alpha.calls[0].params == {"order_id": OID, "user_id": "user_abc"}
    assert world.gateway.asked == []


async def test_provider_down_during_the_check_is_503(world):
    world.alpha.answers.append(_row())
    world.gateway.error = PaymentError("razorpay unreachable")
    with pytest.raises(ApiError) as error:
        await world.check()
    assert error.value.status == 503


async def test_logs_hold_no_person_or_payment_id(world, caplog):
    caplog.set_level(logging.INFO)
    await world.buy()
    world.gateway.state = _state()
    world.alpha.answers.append(_row())
    await world.webhook()
    assert "order created" in caplog.text and "payment received" in caplog.text
    everything = caplog.text + str([record.__dict__ for record in caplog.records])
    assert "user_abc" not in everything and "pay_1" not in everything
    assert "rzp.io" not in everything


# --- the month before, for Pro monthly's carry-over (docs/ANSWERS.md, row 144) ----------------

PRO_MONTHLY_NOW = ActivePlan(plan=get_plan("pro_monthly"), started_at=NOW)


async def test_the_month_before_counts_only_when_autopay_ran_on_without_a_gap():
    alpha = FakeDatabase()
    alpha.answers.append({"paid_at": datetime(2026, 11, 21, 9, 30), "plan_ends_at": NOW_DB})
    start = await service.previous_month_start(Databases({"alpha": alpha}), "user_abc",
                                               PRO_MONTHLY_NOW)
    assert start == datetime(2026, 11, 21, 9, 30, tzinfo=UTC)
    [call] = alpha.calls
    # Same founder, same plan, paid before this month, ended no more than the grace before it.
    assert call.params == {"user_id": "user_abc", "plan": "pro_monthly",
                           "started_at": NOW_DB, "ended_after": NOW_DB - timedelta(days=4)}
    assert "user_id = :user_id" in call.sql and "status = 'paid'" in call.sql


async def test_no_month_before_means_no_carry_over():
    alpha = FakeDatabase()
    alpha.answers.append(None)  # the first month, or a month after a gap
    assert await service.previous_month_start(Databases({"alpha": alpha}), "user_abc",
                                              PRO_MONTHLY_NOW) is None


@pytest.mark.parametrize("plan", ["free", "starter", "growth", "pro_yearly"])
async def test_plans_without_autopay_never_look_for_a_month_before(plan):
    alpha = FakeDatabase()
    active = ActivePlan(plan=get_plan(plan), started_at=None if plan == "free" else NOW)
    assert await service.previous_month_start(Databases({"alpha": alpha}), "user_abc",
                                              active) is None
    assert alpha.calls == []
