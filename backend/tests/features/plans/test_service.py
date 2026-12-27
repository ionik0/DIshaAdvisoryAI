"""The plan table and the Strategist's allow-list (CLAUDE.md rules 18 and 30)."""

from decimal import Decimal

import pytest

from app.features.plans import service
from app.features.plans.config import FULL_BOARD, PLANS, TOKENS
from app.features.plans.models import Billing, ModelTier, PlanId, Refill, TokenType, WhenUsedUp
from app.features.plans.service import AgentRole as A
from app.features.plans.service import PlanRuleError, UnknownPlanError

# --- the table: values from Disha_plan2.pdf ---------------------------------------------------


def test_every_plan_once_in_order():
    assert [p.id for p in PLANS] == list(PlanId)
    assert [p.id for p in PLANS] == [
        PlanId.FREE, PlanId.STARTER, PlanId.GROWTH, PlanId.PRO_MONTHLY, PlanId.PRO_YEARLY
    ]


def test_only_paid_plans_can_upload_documents():
    # ANSWERS 107: document upload is part of the paid plans.
    assert {p.id: p.document_upload for p in PLANS} == {
        PlanId.FREE: False, PlanId.STARTER: True, PlanId.GROWTH: True,
        PlanId.PRO_MONTHLY: True, PlanId.PRO_YEARLY: True,
    }


def test_free_plan_is_the_three_agent_board_on_free_models():
    free = service.get_plan("free")
    assert free.agents == (A.STRATEGIST, A.CMO, A.FUNDING_FINDER)
    assert (free.price_inr, free.billing, free.models) == (0, Billing.NONE, ModelTier.FREE)
    assert (free.board_sessions, free.refill) == (3, Refill.WEEKLY)
    assert not hasattr(free, "quick_tasks")  # removed (docs/ANSWERS.md, row 142)
    assert (free.deep_research, free.ad_images, free.calls) == (0, 0, 0)


def test_starter_is_one_time_at_299_and_adds_the_cco():
    starter = service.get_plan("starter")
    assert (starter.price_inr, starter.billing, starter.label) == (
        299, Billing.ONE_TIME, "Ideation stage"
    )
    assert starter.refill is Refill.NEVER
    assert starter.agents == (A.STRATEGIST, A.CMO, A.FUNDING_FINDER, A.CCO)
    assert starter.models is ModelTier.BETTER
    assert (starter.board_sessions, starter.deep_research) == (7, 1)
    assert (starter.calls, starter.ad_images) == (1, 10)
    # Valid 3 months, not the PDF's 6 (ANSWERS row 71).
    assert (starter.expires_after_months, starter.expires_after_extra_days) == (3, 0)


def test_growth_is_one_time_at_599_adds_the_cfo_on_starter_models():
    growth = service.get_plan("growth")
    assert (growth.price_inr, growth.billing, growth.label) == (599, Billing.ONE_TIME, "MVP stage")
    assert growth.agents == (A.STRATEGIST, A.CMO, A.FUNDING_FINDER, A.CCO, A.CFO)
    assert growth.models is ModelTier.BETTER  # same as Starter (ANSWERS row 63)
    assert (growth.board_sessions, growth.deep_research) == (10, 2)
    assert (growth.calls, growth.ad_images, growth.seats) == (1, 15, 1)
    assert growth.refill is Refill.NEVER
    # Valid 3 months + 15 days (ANSWERS row 71).
    assert (growth.expires_after_months, growth.expires_after_extra_days) == (3, 15)


def test_pro_plans_get_all_seven_agents():
    for plan_id in ("pro_monthly", "pro_yearly"):
        assert set(service.allowed_agents(plan_id)) == set(A)
    assert len(FULL_BOARD) == 7


def test_pro_monthly_and_yearly():
    monthly, yearly = service.get_plan("pro_monthly"), service.get_plan("pro_yearly")
    assert (monthly.price_inr, yearly.price_inr) == (2999, 29999)
    assert (monthly.deep_research, yearly.deep_research) == (10, 12)
    assert (monthly.seats, yearly.seats) == (3, 5)
    assert (monthly.carry_over_sessions, yearly.carry_over_sessions) == (10, 15)
    for plan in (monthly, yearly):
        assert (plan.board_sessions, plan.ad_images) == (50, 30)
    # Yearly gives 1 month free (13 months of use); monthly gives none (ANSWERS row 71).
    assert (monthly.free_months, yearly.free_months) == (0, 1)
    # Only yearly has the priority queue.
    assert not any("Priority queue" in extra for extra in monthly.extras)
    assert any("Priority queue" in extra for extra in yearly.extras)


def test_each_plan_adds_agents_never_removes():
    for smaller, bigger in zip(PLANS, PLANS[1:], strict=False):
        assert set(smaller.agents) <= set(bigger.agents)


def test_every_plan_lists_its_services():
    assert all(plan.services for plan in PLANS)


def test_full_consulting_fee_is_not_in_the_catalogue():
    # The ₹10k to ₹1L consulting fee is left out on purpose (ANSWERS row 62).
    text = service.catalogue().model_dump_json()
    assert "10,000" not in text and "1,00,000" not in text and "consulting" not in text.lower()


def test_autopay_only_for_monthly():
    # UPI autopay stops at ₹15,000 a charge, so yearly is one payment (ANSWERS row 85).
    autopay = {p.id for p in PLANS if p.billing is Billing.MONTHLY_AUTOPAY}
    assert autopay == {PlanId.PRO_MONTHLY}
    assert all(p.price_inr < 15000 for p in PLANS if p.id in autopay)


def test_every_plan_paid_once_has_an_end():
    for plan in PLANS:
        paid_once = plan.billing in (Billing.ONE_TIME, Billing.YEARLY)
        assert (plan.expires_after_months is not None) == paid_once
    assert service.get_plan("pro_yearly").expires_after_months == 13


def test_tokens_by_type_and_by_board():
    token = service.get_token(TokenType.PRO_BOARD)
    assert token.runs is PlanId.PRO_MONTHLY
    assert service.token_for_board("pro_monthly") is token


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
    assert [(t.id, t.price_inr, t.runs) for t in TOKENS] == [
        (TokenType.FREE_BOARD, 19, PlanId.FREE),
        (TokenType.STARTER_BOARD, 49, PlanId.STARTER),
        (TokenType.GROWTH_BOARD, 59, PlanId.GROWTH),
        (TokenType.PRO_BOARD, 79, PlanId.PRO_MONTHLY),
    ]


def test_five_tokens_for_the_price_of_four_and_a_half_keeps_paise():
    # Decimal, never float (rule 25); paise kept (ANSWERS row 64).
    assert service.catalogue().token_bundle_size == 5
    assert [t.bundle_price_inr for t in TOKENS] == [
        Decimal("85.50"), Decimal("220.50"), Decimal("265.50"), Decimal("355.50")
    ]
    assert all(isinstance(t.bundle_price_inr, Decimal) for t in TOKENS)


def test_catalogue_is_marked_draft_until_disha_confirms():
    catalogue = service.catalogue()
    assert catalogue.draft is True
    assert (catalogue.extra_call_inr, catalogue.extra_call_promo_inr) == (99, 9)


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
        ("growth", [A.CFO, A.CCO, A.CMO, A.FUNDING_FINDER]),
        ("pro_monthly", [A.CEO, A.CFO, A.COO, A.CMO, A.CCO, A.FUNDING_FINDER]),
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
        ("starter", [A.CFO], "Not on the Starter plan: cfo"),
        ("growth", [A.CEO, A.COO], "Not on the Growth plan: ceo, coo"),
        ("pro_monthly", [A.STRATEGIST], "always present"),
        ("pro_monthly", [A.CFO, A.CFO], "only once"),
    ],
)
def test_invalid_boards(plan_id, executives, text):
    with pytest.raises(PlanRuleError, match=text):
        service.check_board(plan_id, executives)


def test_pro_goes_on_with_the_same_board_on_standard_models():
    pro = service.get_plan("pro_monthly")
    standard = service.on_standard_models(pro)
    assert standard.models is ModelTier.STANDARD
    assert (standard.id, standard.agents, standard.discussion_round) == (
        pro.id, pro.agents, pro.discussion_round
    )
    assert pro.models is ModelTier.PREMIUM  # the catalogue's plan is not changed


@pytest.mark.parametrize("plan_id", ["free", "starter", "growth"])
def test_plans_whose_sessions_stop_have_no_standard_models(plan_id):
    with pytest.raises(ValueError, match="standard"):
        service.on_standard_models(service.get_plan(plan_id))
