"""Usage: cost maths, the per-session meter, saving usage and the daily spending limit."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.llm import FakeLLM
from app.core.db import Databases, DatabaseUnavailableError, DuplicateRowError
from app.core.ports import LLMBusyError
from app.core.security import ApiError
from app.features.usage import service
from app.features.usage.models import ModelPrice

pytestmark = pytest.mark.anyio

FREE = "openai/gpt-oss-20b"
PAID = "test/paid-model"  # a made-up model and price, only in these tests
PAID_PRICE = ModelPrice(input_per_million_usd=Decimal("1.00"),
                        output_per_million_usd=Decimal("5.00"))
# 2026-12-18 20:00 UTC is 2026-12-19 01:30 in India: the India-time day has already changed.
LATE_UTC = datetime(2026, 12, 18, 20, 0, tzinfo=UTC)
IST_DAY = date(2026, 12, 19)
TO_MIDNIGHT_IST_S = 22 * 3600 + 30 * 60
BID, CID = "b" * 32, "c" * 32


@pytest.fixture
def paid_model(monkeypatch):
    monkeypatch.setitem(service.PRICES, PAID, PAID_PRICE)


@pytest.fixture
def alpha() -> FakeDatabase:
    return FakeDatabase()


def _dbs(alpha: FakeDatabase) -> Databases:
    return Databases({"alpha": alpha})


# --- prices and cost ------------------------------------------------------------------------


def test_free_models_cost_nothing():
    assert service.cost_usd(FREE, 6000, 1500) == Decimal("0.000000")


def test_cost_is_exact_decimal(paid_model):
    # 6,000 in at $1/M = $0.006; 1,500 out at $5/M = $0.0075.
    cost = service.cost_usd(PAID, 6000, 1500)
    assert cost == Decimal("0.013500")
    assert isinstance(cost, Decimal)


def test_cost_is_rounded_to_a_millionth_of_a_dollar(paid_model):
    assert service.cost_usd(PAID, 1, 0) == Decimal("0.000001")  # $0.000001 exactly
    assert service.cost_usd(PAID, 0, 1) == Decimal("0.000005")


def test_unknown_model_has_no_price():
    assert not service.price_known("someone/unknown")
    with pytest.raises(service.UnknownPriceError):
        service.cost_usd("someone/unknown", 10, 10)


def test_every_listed_price_is_not_negative():
    for price in service.PRICES.values():
        assert price.input_per_million_usd >= 0 and price.output_per_million_usd >= 0


def test_a_price_cannot_be_negative():
    with pytest.raises(ValueError):
        ModelPrice(input_per_million_usd=Decimal("-1"), output_per_million_usd=Decimal(0))


# --- the meter --------------------------------------------------------------------------------


async def test_meter_adds_up_tokens_per_model_and_passes_replies_on():
    llm = FakeLLM()
    llm.answers.extend(["one", "two", "three"])
    meter = service.Meter(llm)

    first = await meter.complete("big", "sys", "x" * 400, 300, True)  # FakeLLM: 100 in, 10 out
    await meter.complete("small", "sys", "x" * 40, 1500, True)
    await meter.complete("big", "sys", "x" * 80, 1500, False)

    assert first.text == "one"
    assert len(llm.calls) == 3 and llm.calls[2].json_mode is False
    assert meter.totals["big"].calls == 2
    assert meter.totals["big"].input_tokens == 120
    assert meter.totals["big"].output_tokens == 20
    assert meter.totals["small"].calls == 1


async def test_meter_counts_nothing_for_a_failed_call():
    llm = FakeLLM()
    llm.answers.append(LLMBusyError("busy"))
    meter = service.Meter(llm)
    with pytest.raises(LLMBusyError):
        await meter.complete("big", "sys", "user", 300, True)
    assert meter.totals == {}


async def test_closing_the_meter_leaves_the_real_client_open():
    llm = FakeLLM()
    await service.Meter(llm).close()
    assert not llm.closed


# --- check_budget -----------------------------------------------------------------------------


async def test_free_models_always_pass_without_a_database_call(alpha):
    await service.check_budget(_dbs(alpha), [FREE, "openai/gpt-oss-120b"], Decimal(0))
    assert alpha.calls == []


async def test_a_model_without_a_price_is_refused(alpha):
    with pytest.raises(ApiError) as caught:
        await service.check_budget(_dbs(alpha), [FREE, "someone/unknown"], Decimal(100))
    assert (caught.value.status, caught.value.code) == (503, "board_unavailable")
    assert alpha.calls == []


async def test_paid_models_are_off_while_the_limit_is_zero(alpha, paid_model):
    with pytest.raises(ApiError) as caught:
        await service.check_budget(_dbs(alpha), [FREE, PAID], Decimal(0))
    assert caught.value.status == 503
    assert alpha.calls == []


async def test_paid_models_pass_below_the_limit(alpha, paid_model):
    alpha.answers.append({"cost_usd": Decimal("4.99")})
    await service.check_budget(_dbs(alpha), [PAID], Decimal(5), now=LATE_UTC)
    call = alpha.calls[0]
    assert call.sql.startswith("SELECT cost_usd FROM daily_spend WHERE spend_day = :spend_day")
    assert call.params == {"spend_day": IST_DAY}  # the India-time day


async def test_nothing_spent_today_passes(alpha, paid_model):
    alpha.answers.append(None)  # no row yet today
    await service.check_budget(_dbs(alpha), [PAID], Decimal(5), now=LATE_UTC)


@pytest.mark.parametrize("spent", ["5.00", "5.01", "80"])
async def test_paid_models_stop_at_the_limit_until_midnight_india_time(alpha, paid_model, spent):
    alpha.answers.append({"cost_usd": Decimal(spent)})
    with pytest.raises(ApiError) as caught:
        await service.check_budget(_dbs(alpha), [PAID], Decimal(5), now=LATE_UTC)
    error = caught.value
    assert (error.status, error.code) == (503, "board_unavailable")
    assert error.headers == {"Retry-After": str(TO_MIDNIGHT_IST_S)}
    # The message says nothing about limits, money or models (rule 24).
    assert "spend" not in error.detail.lower() and "$" not in error.detail


async def test_check_budget_database_down_is_unavailable(alpha, paid_model):
    alpha.answers.append(DatabaseUnavailableError("alpha", "down"))
    with pytest.raises(DatabaseUnavailableError):
        await service.check_budget(_dbs(alpha), [PAID], Decimal(5))


# --- record -----------------------------------------------------------------------------------


def _meter(**totals_by_model) -> service.Meter:
    meter = service.Meter(FakeLLM())
    for model, (calls, tokens_in, tokens_out) in totals_by_model.items():
        totals = meter.totals.setdefault(model, service.ModelTotals())
        totals.calls, totals.input_tokens, totals.output_tokens = calls, tokens_in, tokens_out
    return meter


async def _record(alpha, meter) -> Decimal:
    return await service.record(_dbs(alpha), meter, "user_abc", BID, CID, "board_session",
                                now=LATE_UTC)


async def test_free_session_saves_one_row_per_model_and_no_spend(alpha):
    meter = _meter(**{FREE: (3, 9000, 900), "openai/gpt-oss-120b": (2, 7000, 1200)})

    total = await _record(alpha, meter)

    assert total == Decimal(0)
    assert len(alpha.calls) == 1  # one round trip for all models (rule 36)
    call = alpha.calls[0]
    assert (call.method, call.sql.split()[2]) == ("execute_many", "model_usage")
    rows = {row["model"]: row for row in call.params}
    assert rows[FREE]["calls"] == 3
    assert rows[FREE]["input_tokens"] == 9000 and rows[FREE]["output_tokens"] == 900
    assert rows[FREE]["cost_usd"] == Decimal("0.000000")
    for row in call.params:  # every row carries its business and owner (rule 9)
        assert (row["business_id"], row["user_id"], row["chat_id"]) == (BID, "user_abc", CID)
        assert row["kind"] == "board_session" and row["created_at"] == LATE_UTC
        assert len(row["usage_id"]) == 32


async def test_paid_session_adds_its_cost_to_the_days_total(alpha, paid_model):
    meter = _meter(**{PAID: (2, 12000, 3000), FREE: (1, 100, 10)})

    total = await _record(alpha, meter)

    assert total == Decimal("0.027000")  # 12,000 x $1/M + 3,000 x $5/M
    spend = alpha.calls[1]
    assert spend.sql.startswith("MERGE INTO daily_spend")
    assert spend.params == {"spend_day": IST_DAY, "cost_usd": Decimal("0.027000")}


async def test_two_sessions_starting_the_day_at_once_retry_the_merge(alpha, paid_model):
    alpha.answers.extend([1, DuplicateRowError("taken"), 1])
    await _record(alpha, _meter(**{PAID: (1, 1000, 100)}))
    merges = [c for c in alpha.calls if c.sql.startswith("MERGE INTO daily_spend")]
    assert len(merges) == 2


async def test_no_calls_saves_nothing(alpha):
    assert await _record(alpha, service.Meter(FakeLLM())) == Decimal(0)
    assert alpha.calls == []


async def test_a_database_problem_is_logged_not_raised(alpha, paid_model, caplog):
    alpha.answers.append(DatabaseUnavailableError("alpha", "down"))
    total = await _record(alpha, _meter(**{PAID: (1, 1000, 100)}))
    assert total == Decimal("0.001500")
    assert "usage not saved" in caplog.text


async def test_no_databases_set_up_is_logged_not_raised(paid_model, caplog):
    meter = _meter(**{PAID: (1, 1000, 100)})
    await service.record(Databases({}), meter, "user_abc", BID, CID, "board_session")
    assert "usage not saved" in caplog.text


async def test_unknown_model_is_saved_with_no_cost(alpha):
    total = await _record(alpha, _meter(**{"someone/unknown": (1, 10, 10)}))
    assert total == Decimal(0)
    assert alpha.calls[0].params[0]["cost_usd"] is None


async def test_the_log_holds_counts_only(alpha, caplog):
    caplog.set_level("INFO")
    await _record(alpha, _meter(**{FREE: (1, 100, 10)}))
    record = next(r for r in caplog.records if r.getMessage() == "usage saved")
    assert set(record.__dict__) >= {"models", "calls", "tokens", "cost_usd"}
    assert BID not in caplog.text and "user_abc" not in caplog.text  # no IDs or personal data
