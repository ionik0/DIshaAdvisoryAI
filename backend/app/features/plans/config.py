"""The plan table: the only copy in code (docs/BOARD.md has the same table; change both together).

Source: Disha_plan2.pdf ("Case A", 16 December 2026): Free < Starter < Growth < Pro (monthly or
yearly). It replaced Disha_AI_Pricing_Draft_v4.pdf: the Pro pack became Growth (docs/ANSWERS.md,
rows 61 to 64). Not shown anywhere: the full consulting fee (agreed outside the app).
Changed after the PDF (row 71): Starter valid 3 months, Growth 3 months + 15 days, Pro yearly
1 month free.
Every value can still change until Disha confirms it: edit the values here, nothing else.
"""

from __future__ import annotations

from decimal import Decimal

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
GROWTH_BOARD = (*STARTER_BOARD, AgentRole.CFO)
FULL_BOARD = (
    AgentRole.STRATEGIST,
    AgentRole.CMO,
    AgentRole.CFO,
    AgentRole.FUNDING_FINDER,
    AgentRole.CEO,
    AgentRole.COO,
    AgentRole.CCO,
)

EXTRA_CALL_INR = 99
EXTRA_CALL_PROMO_INR = 9

PLANS: tuple[Plan, ...] = (
    Plan(
        id=PlanId.FREE,
        name="Free",
        label=None,
        price_inr=0,
        billing=Billing.NONE,
        agents=FREE_BOARD,
        models=ModelTier.FREE,
        refill=Refill.WEEKLY,
        board_sessions=3,
        when_used_up=WhenUsedUp.BUY_TOKEN,
        deep_research=0,
        quick_tasks=3,
        quick_tasks_refill=Refill.DAILY,
        calls=0,  # each call costs ₹99, or ₹9 with a promo code
        ad_images=0,
        seats=1,
        carry_over_sessions=0,
        expires_after_months=None,
        services=(
            "Idea validation: basic market research for your idea",
            "Funding schemes: matching government schemes",
            "Verdict: one consolidated answer with a clear verdict",
            "Consultant call: ₹99, or ₹9 with a promo code",
            "Extra session: ₹19 token any time",
        ),
    ),
    Plan(
        id=PlanId.STARTER,
        name="Starter",
        label="Ideation stage",
        price_inr=299,
        billing=Billing.ONE_TIME,
        agents=STARTER_BOARD,
        models=ModelTier.BETTER,
        refill=Refill.NEVER,
        board_sessions=7,
        when_used_up=WhenUsedUp.BUY_TOKEN,
        deep_research=1,
        quick_tasks=5,
        quick_tasks_refill=Refill.NEVER,
        calls=1,
        ad_images=10,
        seats=1,
        carry_over_sessions=0,
        expires_after_months=3,  # was 6 in the PDF (ANSWERS row 71)
        discussion_round=True,
        document_upload=True,  # "Included in every paid plan" (ANSWERS 107)
        services=(
            "Market research: size, trends, segments, competitors",
            "Idea and data validation: demand, problem fit, willingness to pay, assumptions",
            "Competitor report: with a validation kit and where to market",
            "Starter datasets: for your industry",
            "Funding schemes: matches, eligibility check, application packs, deadline alerts",
            "First sales: scripts, cold emails, objection handling",
            "Next steps: toward a first version",
        ),
    ),
    Plan(
        id=PlanId.GROWTH,
        name="Growth",
        label="MVP stage",
        price_inr=599,
        billing=Billing.ONE_TIME,
        agents=GROWTH_BOARD,
        models=ModelTier.BETTER,  # same models as Starter (docs/ANSWERS.md, row 63)
        refill=Refill.NEVER,
        board_sessions=10,
        when_used_up=WhenUsedUp.BUY_TOKEN,
        deep_research=2,
        quick_tasks=10,
        quick_tasks_refill=Refill.NEVER,
        calls=1,
        ad_images=15,
        seats=1,
        carry_over_sessions=0,
        expires_after_months=3,  # 3 months + 15 days; was 6 in the PDF (ANSWERS row 71)
        expires_after_extra_days=15,
        discussion_round=True,
        document_upload=True,  # "Included in every paid plan" (ANSWERS 107)
        services=(
            "Product planning: feature priorities, roadmap, build or buy",
            "Customer discovery: interview guides, feedback analysis",
            "Basic finance: budget, burn rate, runway, break-even (calculators)",
            "Pricing calculator: and runway check",
            "Launch plan: and early go-to-market",
            "Benchmark datasets: competitor and pricing benchmarks",
        ),
    ),
    Plan(
        id=PlanId.PRO_MONTHLY,
        name="Pro monthly",
        label="Early traction stage",
        price_inr=2999,
        billing=Billing.MONTHLY_AUTOPAY,
        agents=FULL_BOARD,
        models=ModelTier.PREMIUM,
        refill=Refill.MONTHLY,
        board_sessions=50,
        when_used_up=WhenUsedUp.UNLIMITED_STANDARD,
        deep_research=10,
        quick_tasks=None,
        quick_tasks_refill=Refill.MONTHLY,
        calls=2,
        ad_images=30,
        seats=3,
        carry_over_sessions=10,
        expires_after_months=None,
        discussion_round=True,
        document_upload=True,  # "Included in every paid plan" (ANSWERS 107)
        extras=("Model swap",),
        services=(
            "Financial model: revenue model, unit economics, projections, Excel download",
            "Forecasting and cash flow: best, base and worst case, with runway alerts",
            "Fundraising prep: pitch deck outline, valuation guidance, investor list, "
            "readiness check",
            "Growth and scaling marketing: channels, campaigns, CAC tracking, retention, brand",
            "Sales and revenue: pipeline review, conversion, pricing optimisation",
            "Team and operations: roles, hiring plan, job descriptions, processes",
            "Compliance checklist: GST, MCA filings, trademark",
            "Funding datasets: funding trends, comparable startups, investor activity",
            "Weekly check-in: what changed and what is next, from the Strategist",
        ),
    ),
    Plan(
        id=PlanId.PRO_YEARLY,
        name="Pro yearly",
        label="All-in-one scaling",
        price_inr=29999,
        billing=Billing.YEARLY,
        agents=FULL_BOARD,
        models=ModelTier.PREMIUM,
        refill=Refill.MONTHLY,
        board_sessions=50,
        when_used_up=WhenUsedUp.UNLIMITED_STANDARD,
        deep_research=12,
        quick_tasks=None,
        quick_tasks_refill=Refill.MONTHLY,
        calls=2,
        ad_images=30,
        seats=5,
        carry_over_sessions=15,
        expires_after_months=13,
        free_months=1,  # 13 months of use for the yearly price (ANSWERS row 71)
        discussion_round=True,
        document_upload=True,  # "Included in every paid plan" (ANSWERS 107)
        extras=(
            "1 month free: 13 months of use for the yearly price",
            "Model swap",
            "Priority queue: answers first when busy",
            "60-minute strategy review every quarter",
            "Priority call booking",
        ),
        services=(
            "Seed-round readiness: data room checklist, investor metrics, negotiation guidance",
            "Investor reporting: a monthly investor update with key metrics",
            "Deep datasets: market benchmarks, funding rounds, industry growth",
        ),
    ),
)

# Tokens: buy 5 of one type for the price of 4.5.
TOKEN_BUNDLE_SIZE = 5
_BUNDLE_PAYS_FOR = Decimal("4.5")


def _bundle_price(price_inr: int) -> Decimal:
    """Price of a bundle, in rupees and paise (₹19 gives ₹85.50)."""
    return (Decimal(price_inr) * _BUNDLE_PAYS_FOR).quantize(Decimal("0.01"))


TOKENS: tuple[Token, ...] = (
    Token(id=TokenType.FREE_BOARD, name="Free board", price_inr=19,
          bundle_price_inr=_bundle_price(19), runs=PlanId.FREE, valid_months=6),
    Token(id=TokenType.STARTER_BOARD, name="Starter board", price_inr=49,
          bundle_price_inr=_bundle_price(49), runs=PlanId.STARTER, valid_months=6),
    Token(id=TokenType.GROWTH_BOARD, name="Growth board", price_inr=59,
          bundle_price_inr=_bundle_price(59), runs=PlanId.GROWTH, valid_months=6),
    Token(id=TokenType.PRO_BOARD, name="Pro board", price_inr=79,
          bundle_price_inr=_bundle_price(79), runs=PlanId.PRO_MONTHLY, valid_months=6),
)
