"""The plan table: the only copy in code (docs/BOARD.md has the same table; change both together).

Source: Disha_AI_Pricing_Draft_v4.pdf (2 December 2026).
AGREED in the PDF: the Free plan and its 3 agents, Starter at ₹299 one-time only, one call per pack,
extra call ₹99 (₹9 with a promo code), autopay only for monthly and yearly, one-time packs give
everything at once, the ₹19 token for the Free board.
Everything else (Pro prices, session counts, deep research, quick tasks, seats, carry-over, expiry,
the ₹49 and ₹79 tokens) is SUGGESTED and may change: edit the values here, nothing else.
"""

from __future__ import annotations

from app.features.plans.models import (
    AgentRole,
    Billing,
    ModelTier,
    Plan,
    PlanId,
    Refill,
    Token,
    TokenType,
    WhenUsedUp,
)

DRAFT = True  # set to False once Disha confirms every value

FREE_BOARD = (AgentRole.STRATEGIST, AgentRole.CMO, AgentRole.FUNDING_FINDER)
STARTER_BOARD = (*FREE_BOARD, AgentRole.CCO)
FULL_BOARD = (
    AgentRole.STRATEGIST,
    AgentRole.CMO,
    AgentRole.CFO,
    AgentRole.FUNDING_FINDER,
    AgentRole.CEO,
    AgentRole.COO,
    AgentRole.CCO,
)

PLANS: tuple[Plan, ...] = (
    Plan(
        id=PlanId.FREE,
        name="Free",
        price_inr=0,
        billing=Billing.NONE,
        agents=FREE_BOARD,
        models=ModelTier.FREE,
        refill=Refill.WEEKLY,
        board_sessions=3,
        when_used_up=WhenUsedUp.BUY_TOKEN,
        deep_research=0,
        quick_tasks=0,
        calls=0,  # the first call costs ₹9 with a promo code, ₹99 without
        seats=1,
        carry_over_sessions=0,
        expires_after_months=None,
    ),
    Plan(
        id=PlanId.STARTER,
        name="Starter",
        price_inr=299,
        billing=Billing.ONE_TIME,
        agents=STARTER_BOARD,
        models=ModelTier.STARTER,
        refill=Refill.NEVER,
        board_sessions=7,
        when_used_up=WhenUsedUp.BUY_TOKEN,
        deep_research=1,
        quick_tasks=5,
        calls=1,
        seats=1,
        carry_over_sessions=0,
        expires_after_months=6,
        discussion_round=True,
    ),
    Plan(
        id=PlanId.PRO_PACK,
        name="Pro pack",
        price_inr=999,
        billing=Billing.ONE_TIME,
        agents=FULL_BOARD,
        models=ModelTier.PREMIUM,
        refill=Refill.NEVER,
        board_sessions=12,
        when_used_up=WhenUsedUp.BUY_TOKEN,
        deep_research=3,
        quick_tasks=15,
        calls=2,
        seats=3,
        carry_over_sessions=0,
        expires_after_months=6,
        discussion_round=True,
    ),
    Plan(
        id=PlanId.PRO_MONTHLY,
        name="Pro monthly",
        price_inr=2999,
        billing=Billing.MONTHLY_AUTOPAY,
        agents=FULL_BOARD,
        models=ModelTier.PREMIUM,
        refill=Refill.MONTHLY,
        board_sessions=50,
        when_used_up=WhenUsedUp.UNLIMITED_STANDARD,
        deep_research=10,
        quick_tasks=None,
        calls=2,
        seats=3,
        carry_over_sessions=10,
        expires_after_months=None,
        discussion_round=True,
        extras=("Priority queue",),
    ),
    Plan(
        id=PlanId.PRO_YEARLY,
        name="Pro yearly",
        price_inr=29999,
        billing=Billing.YEARLY_AUTOPAY,
        agents=FULL_BOARD,
        models=ModelTier.PREMIUM,
        refill=Refill.MONTHLY,
        board_sessions=50,
        when_used_up=WhenUsedUp.UNLIMITED_STANDARD,
        deep_research=12,
        quick_tasks=None,
        calls=2,
        seats=5,
        carry_over_sessions=15,
        expires_after_months=None,
        discussion_round=True,
        extras=(
            "Priority queue",
            "60-minute strategy review every quarter",
            "Priority call booking",
        ),
    ),
)

TOKENS: tuple[Token, ...] = (
    Token(id=TokenType.FREE_BOARD, name="Free board", price_inr=19, runs=PlanId.FREE,
          valid_months=6),
    Token(id=TokenType.STARTER_BOARD, name="Starter board", price_inr=49, runs=PlanId.STARTER,
          valid_months=6),
    Token(id=TokenType.PRO_BOARD, name="Pro board", price_inr=79, runs=PlanId.PRO_PACK,
          valid_months=6),
)

EXTRA_CALL_INR = 99
EXTRA_CALL_PROMO_INR = 9
