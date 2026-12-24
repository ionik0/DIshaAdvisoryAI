"""Billing reads for the admin dashboard: plans for a page of founders, plan counts, and one
founder's payments. Read-only; fakes only."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.features.billing import repository, service

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 24, 9, 0, tzinfo=UTC)
PAID = datetime(2026, 12, 1, 9, 0)  # as Oracle gives it back: UTC without the zone
ENDS = datetime(2027, 3, 1, 9, 0)


def _dbs(alpha: FakeDatabase) -> Databases:
    return Databases({"alpha": alpha})


async def test_plans_for_a_page_is_one_query_and_missing_means_free():
    alpha = FakeDatabase()
    alpha.answers.append([{"user_id": "user_a", "plan": "growth", "paid_at": PAID,
                           "plan_ends_at": ENDS}])
    plans = await service.active_plans_for(_dbs(alpha), ["user_a", "user_b"], now=NOW)
    assert plans["user_a"].plan.id == "growth"
    assert plans["user_a"].ends_at == ENDS.replace(tzinfo=UTC)
    assert "user_b" not in plans  # the caller treats a missing founder as Free
    [query] = alpha.calls
    assert (query.params["u0"], query.params["u1"], query.params["u2"]) == ("user_a", "user_b",
                                                                            None)
    assert "ROW_NUMBER() OVER (PARTITION BY o.user_id" in query.sql


def test_the_page_query_uses_the_same_active_rule_as_the_founders_own():
    rule = ("o.status = 'paid' AND o.tokens = 0 AND (o.plan_ends_at > :now "
            "OR (o.plan_ends_at > :grace_after AND EXISTS (SELECT 1 FROM subscriptions s "
            "WHERE s.subscription_id = o.subscription_id AND s.status = 'active')))")
    assert rule in repository._ACTIVE
    assert rule in repository._ACTIVE_FOR_IDS
    assert rule in repository._PLANS_NOW


async def test_more_than_20_founders_is_refused():
    with pytest.raises(ValueError):
        await service.active_plans_for(_dbs(FakeDatabase()), [f"user_{i}" for i in range(21)])


async def test_plan_counts_most_bought_first():
    alpha = FakeDatabase()
    alpha.answers.extend([
        [{"plan": "starter", "founders": 4}],  # on it now
        [
            {"plan": "growth", "kind": "plan", "founders": 2, "purchases": 2, "tokens": 0},
            {"plan": "starter", "kind": "plan", "founders": 5, "purchases": 6, "tokens": 0},
            {"plan": "free", "kind": "tokens", "founders": 3, "purchases": 4, "tokens": 8},
        ],
    ])
    counts = await service.plan_counts(_dbs(alpha), now=NOW)
    assert [(c.plan, c.kind, c.on_it_now, c.purchases) for c in counts] == [
        ("starter", "plan", 4, 6), ("free", "tokens", 0, 4), ("growth", "plan", 0, 2)]
    assert counts[1].tokens == 8
    assert [c.plan_name for c in counts] == ["Starter", "Free", "Growth"]  # from the catalogue


async def test_founder_billing_shows_plan_autopay_tokens_and_payments():
    alpha = FakeDatabase()
    alpha.answers.extend([
        {"plan": "pro_monthly", "paid_at": PAID, "plan_ends_at": ENDS},  # the active plan
        [{"subscription_id": "s" * 32, "provider_id": "sub_1", "status": "active"}],
        [{"plan": "starter", "tokens_left": 3, "first_ends_at": ENDS}],
        [
            {"order_id": "o" * 32, "plan": "free", "tokens": 5, "amount_paise": 8550,
             "status": "created", "subscription_id": None, "created_at": PAID, "paid_at": None,
             "plan_ends_at": None},
            {"order_id": "p" * 32, "plan": "pro_monthly", "tokens": 0, "amount_paise": 299900,
             "status": "paid", "subscription_id": "s" * 32, "created_at": PAID,
             "paid_at": PAID, "plan_ends_at": ENDS},
        ],
        [
            {"subscription_id": "s" * 32, "plan": "pro_monthly", "amount_paise": 299900,
             "status": "active", "created_at": PAID},
        ],
    ])
    out = await service.founder_billing(_dbs(alpha), "user_a", now=NOW)
    assert (out.plan, out.autopay) == ("pro_monthly", True)
    assert out.ends_at == ENDS.replace(tzinfo=UTC)
    assert out.tokens[0].left == 3
    waiting, paid = out.payments
    assert (waiting.status, waiting.amount_inr, waiting.tokens) == ("pending", Decimal("85.50"), 5)
    assert (paid.status, paid.amount_inr, paid.autopay) == ("paid", Decimal("2999.00"), True)
    assert paid.paid_at == PAID.replace(tzinfo=UTC)
    [setup] = out.autopay_setups
    assert (setup.subscription_id, setup.status, setup.amount_inr) == ("s" * 32, "active",
                                                                       Decimal("2999.00"))
    assert setup.created_at == PAID.replace(tzinfo=UTC)
    # Every query is about this one founder; payment page links are never read.
    for call in alpha.calls:
        assert call.params["user_id"] == "user_a"
    assert all("link_url" not in c.sql for c in alpha.calls)
