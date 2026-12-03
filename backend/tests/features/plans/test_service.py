"""The plan table and the Strategist's allow-list (CLAUDE.md rules 18 and 30)."""

import pytest

from app.features.plans import service
from app.features.plans.config import FULL_BOARD, PLANS, TOKENS
from app.features.plans.models import Billing, PlanId, Refill, TokenType, WhenUsedUp
from app.features.plans.service import AgentRole as A
from app.features.plans.service import PlanRuleError, UnknownPlanError

# --- the table: agreed values from the pricing PDF v4 -----------------------------------------


def test_every_plan_once_in_order():
    assert [p.id for p in PLANS] == list(PlanId)


def test_free_plan_is_the_three_agent_board_on_free_models():
    free = service.get_plan("free")
    assert free.agents == (A.STRATEGIST, A.CMO, A.FUNDING_FINDER)
    assert (free.price_inr, free.billing, free.models) == (0, Billing.NONE, "free")
    assert (free.board_sessions, free.refill) == (3, Refill.WEEKLY)


def test_starter_is_one_time_at_299_and_adds_the_cco():
    starter = service.get_plan("starter")
    assert (starter.price_inr, starter.billing) == (299, Billing.ONE_TIME)
    assert starter.refill is Refill.NEVER
    assert starter.agents == (A.STRATEGIST, A.CMO, A.FUNDING_FINDER, A.CCO)
    assert starter.calls == 1


def test_pro_plans_get_all_seven_agents():
    for plan_id in ("pro_pack", "pro_monthly", "pro_yearly"):
        assert set(service.allowed_agents(plan_id)) == set(A)
    assert len(FULL_BOARD) == 7


def test_autopay_only_for_monthly_and_yearly():
    autopay_kinds = (Billing.MONTHLY_AUTOPAY, Billing.YEARLY_AUTOPAY)
    autopay = {p.id for p in PLANS if p.billing in autopay_kinds}
    assert autopay == {PlanId.PRO_MONTHLY, PlanId.PRO_YEARLY}


def test_one_time_packs_never_refill():
    for plan in PLANS:
        if plan.billing is Billing.ONE_TIME:
            assert plan.refill is Refill.NEVER and plan.carry_over_sessions == 0


def test_subscriptions_keep_going_on_standard_models():
    for plan_id in ("pro_monthly", "pro_yearly"):
        assert service.get_plan(plan_id).when_used_up is WhenUsedUp.UNLIMITED_STANDARD


def test_every_plan_has_the_strategist():
    assert all(p.agents[0] is A.STRATEGIST for p in PLANS)


def test_tokens():
    assert [(t.id, t.price_inr) for t in TOKENS] == [
        (TokenType.FREE_BOARD, 19),
        (TokenType.STARTER_BOARD, 49),
        (TokenType.PRO_BOARD, 79),
    ]


def test_catalogue_is_marked_draft_until_disha_confirms():
    catalogue = service.catalogue()
    assert catalogue.draft is True
    assert (catalogue.extra_call_inr, catalogue.extra_call_promo_inr) == (99, 9)


def test_everyone_is_on_free_until_billing_exists():
    assert service.current_plan("user_abc").id is PlanId.FREE


@pytest.mark.parametrize("bad", ["", "gold", "FREE", "stage1"])
def test_unknown_plan(bad):
    with pytest.raises(UnknownPlanError):
        service.get_plan(bad)


# --- check_board (rule 30): the Strategist's picks --------------------------------------------


@pytest.mark.parametrize(
    ("plan_id", "executives"),
    [
        ("free", []),
        ("free", [A.CMO, A.FUNDING_FINDER]),
        ("starter", [A.CCO]),
        ("pro_pack", [A.CEO, A.CFO, A.COO, A.CMO, A.CCO, A.FUNDING_FINDER]),
    ],
)
def test_valid_boards(plan_id, executives):
    service.check_board(plan_id, executives)


@pytest.mark.parametrize(
    ("plan_id", "executives", "text"),
    [
        ("free", [A.CFO], "Not on the Free plan: cfo"),
        ("free", [A.CEO, A.CCO], "Not on the Free plan: cco, ceo"),
        ("starter", [A.COO], "Not on the Starter plan: coo"),
        ("pro_monthly", [A.STRATEGIST], "always present"),
        ("pro_monthly", [A.CFO, A.CFO], "only once"),
    ],
)
def test_invalid_boards(plan_id, executives, text):
    with pytest.raises(PlanRuleError, match=text):
        service.check_board(plan_id, executives)
