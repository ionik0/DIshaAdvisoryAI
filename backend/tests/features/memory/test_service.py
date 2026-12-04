"""memory: business facts, with a fake Alpha database."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.core.security import ApiError
from app.features.memory import service
from app.features.memory.config import MAX_PENDING_PER_BUSINESS, FactKind
from app.features.users.service import CurrentUser
from app.features.verdicts.service import NewFact

pytestmark = pytest.mark.anyio

ME = CurrentUser(user_id="user_abc")
WHEN = datetime(2026, 12, 3, 9, 0, tzinfo=UTC)
BID, CID, FID = "b" * 32, "c" * 32, "f" * 32
BUSINESS_ROW = {
    "business_id": BID, "name": "Kulhad Co.", "industry": "food-beverage",
    "business_size": "micro", "team_size": Decimal(2), "capital_inr": None, "users_count": None,
    "paying_users": None, "created_at": WHEN,
}
QUESTION = "We sell kulhad chai in Pune at ₹40 a cup and spend Rs 60,000 a month. Price up?"


def _fact_row(kind, value, status="confirmed", fact_id=FID) -> dict:
    return {"fact_id": fact_id, "kind": kind, "value": value, "status": status,
            "created_at": WHEN}


# --- cleaning values --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "raw", "clean"),
    [
        (FactKind.MONTHLY_EXPENSES_INR, "₹60,000", "60000"),
        (FactKind.PRICE_PER_UNIT_INR, "Rs. 40.50", "40.5"),
        (FactKind.CASH_INR, "25,00,000/-", "2500000"),
        (FactKind.CUSTOMERS, "1,200", "1200"),
        (FactKind.CITY, "  Pune  ", "Pune"),
        (FactKind.MONTHLY_EXPENSES_INR, "1.234", None),  # 3 decimals
        (FactKind.CASH_INR, "-5", None),
        (FactKind.TEAM_SIZE, "2.5", None),
        (FactKind.TEAM_SIZE, "2000000", None),
        (FactKind.CUSTOMERS, "many", None),
        (FactKind.CUSTOMERS, "NaN", None),
        (FactKind.CITY, "Pu\nne", None),
        (FactKind.TARGET_CUSTOMER, "x" * 81, None),
    ],
)
def test_clean(kind, raw, clean):
    assert service._clean(kind, raw) == clean


# --- spotted facts (from the verdict) ---------------------------------------------------------


async def test_spotted_facts_in_the_founders_words_are_saved_as_pending():
    alpha = FakeDatabase()
    spotted = [
        NewFact(kind="price_per_unit_inr", value="₹40"),
        NewFact(kind="monthly_expenses_inr", value="Rs 60,000"),
        NewFact(kind="city", value="pune"),
    ]
    pending = await service.add_spotted(Databases({"alpha": alpha}), BID, CID, spotted, QUESTION)

    assert [(f.kind, f.value, f.status) for f in pending] == [
        ("price_per_unit_inr", "40", "pending"),
        ("monthly_expenses_inr", "60000", "pending"),
        ("city", "pune", "pending"),
    ]
    insert = alpha.calls[-1]
    assert insert.method == "execute_many"
    assert all(row["business_id"] == BID and row["source_chat_id"] == CID for row in insert.params)


@pytest.mark.parametrize(
    "fact",
    [
        NewFact(kind="monthly_revenue_inr", value="₹5,00,000"),  # not in the question
        NewFact(kind="city", value="Mumbai"),  # not in the question
        NewFact(kind="valuation_inr", value="₹40"),  # not on the list
        NewFact(kind="price_per_unit_inr", value="forty"),  # not a number
    ],
)
async def test_made_up_or_unknown_facts_are_dropped(fact):
    alpha = FakeDatabase()
    assert await service.add_spotted(Databases({"alpha": alpha}), BID, CID, [fact], QUESTION) == []
    assert all(call.method != "execute_many" for call in alpha.calls)


async def test_known_facts_are_not_added_twice():
    alpha = FakeDatabase()
    alpha.answers.append([_fact_row("price_per_unit_inr", "40", "pending")])
    spotted = [NewFact(kind="price_per_unit_inr", value="₹40"),
               NewFact(kind="price_per_unit_inr", value="40")]
    assert await service.add_spotted(Databases({"alpha": alpha}), BID, CID, spotted, QUESTION) == []


async def test_pending_facts_are_capped():
    alpha = FakeDatabase()
    full = [_fact_row("city", f"c{i}", "pending", f"{i:032d}")
            for i in range(MAX_PENDING_PER_BUSINESS)]
    alpha.answers.append(full)
    spotted = [NewFact(kind="price_per_unit_inr", value="₹40")]
    assert await service.add_spotted(Databases({"alpha": alpha}), BID, CID, spotted, QUESTION) == []


async def test_nothing_spotted_touches_nothing():
    alpha = FakeDatabase()
    assert await service.add_spotted(Databases({"alpha": alpha}), BID, CID, [], QUESTION) == []
    assert alpha.calls == []


# --- facts for the board ----------------------------------------------------------------------


async def test_only_confirmed_facts_reach_the_board():
    alpha = FakeDatabase()
    alpha.answers.append([
        _fact_row("monthly_expenses_inr", "250000"),
        _fact_row("customers", "1200"),
        _fact_row("city", "Pune"),
        _fact_row("cash_inr", "999", "pending"),
    ])
    lines = await service.context_lines(Databases({"alpha": alpha}), BID)
    assert lines == "Monthly expenses: ₹2,50,000\nCustomers: 1,200\nCity: Pune"
    assert alpha.calls[0].params == {"business_id": BID, "limit": 100}


# --- the founder's actions --------------------------------------------------------------------


async def test_list_facts_splits_confirmed_and_pending():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, [
        _fact_row("city", "Pune"), _fact_row("cash_inr", "999", "pending", "e" * 32),
    ]])
    facts = await service.list_facts(Databases({"alpha": alpha}), ME, BID)
    assert [f.value for f in facts.confirmed] == ["Pune"]
    assert [f.label for f in facts.pending] == ["Cash in bank"]


async def test_confirm_replaces_the_older_value():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, _fact_row("cash_inr", "300000", "pending"), 1, 1])
    fact = await service.decide(Databases({"alpha": alpha}), ME, BID, FID, confirm=True)
    assert fact.status == "confirmed"
    replace, decide = alpha.calls[2], alpha.calls[3]
    assert "SET status = 'replaced'" in replace.sql and replace.params["kind"] == "cash_inr"
    assert decide.params["status"] == "confirmed" and decide.params["business_id"] == BID


async def test_reject_leaves_confirmed_values_alone():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, _fact_row("cash_inr", "300000", "pending"), 1])
    fact = await service.decide(Databases({"alpha": alpha}), ME, BID, FID, confirm=False)
    assert fact.status == "rejected"
    assert not any("'replaced'" in call.sql for call in alpha.calls)


async def test_deciding_a_fact_that_is_not_pending_is_404():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, None])
    with pytest.raises(ApiError) as error:
        await service.decide(Databases({"alpha": alpha}), ME, BID, FID, confirm=True)
    assert error.value.status == 404


async def test_deciding_at_the_same_moment_is_404():
    alpha = FakeDatabase()
    alpha.answers.extend([BUSINESS_ROW, _fact_row("cash_inr", "1", "pending"), 0])
    with pytest.raises(ApiError):
        await service.decide(Databases({"alpha": alpha}), ME, BID, FID, confirm=False)


async def test_set_fact_is_confirmed_at_once():
    alpha = FakeDatabase()
    alpha.answers.append(BUSINESS_ROW)
    fact = await service.set_fact(
        Databases({"alpha": alpha}), ME, BID, FactKind.CASH_INR, "₹3,00,000"
    )
    assert (fact.value, fact.status) == ("300000", "confirmed")
    assert alpha.calls[-1].params[0]["decided_at"] is not None


async def test_set_fact_with_a_bad_value_is_422():
    alpha = FakeDatabase()
    alpha.answers.append(BUSINESS_ROW)
    with pytest.raises(ApiError) as error:
        await service.set_fact(Databases({"alpha": alpha}), ME, BID, FactKind.TEAM_SIZE, "2.5")
    assert (error.value.status, error.value.code) == (422, "invalid_value")


async def test_someone_elses_business_is_404():
    with pytest.raises(ApiError) as error:
        await service.list_facts(Databases({"alpha": FakeDatabase()}), ME, BID)
    assert error.value.status == 404
