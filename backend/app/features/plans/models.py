"""Models for plans: what each plan gives a founder (agents, models, allowances)."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class AgentRole(StrEnum):
    """Every agent the boardroom can run."""

    STRATEGIST = "strategist"
    CMO = "cmo"
    CFO = "cfo"
    FUNDING_FINDER = "funding_finder"
    CEO = "ceo"
    COO = "coo"
    CCO = "cco"


class PlanId(StrEnum):
    FREE = "free"
    STARTER = "starter"
    GROWTH = "growth"
    PRO_MONTHLY = "pro_monthly"
    PRO_YEARLY = "pro_yearly"


class Billing(StrEnum):
    """How a plan is paid. Autopay only for monthly; never for packs, yearly or tokens. Yearly is
    one payment because UPI autopay stops at ₹15,000 a charge (docs/ANSWERS.md, row 85)."""

    NONE = "none"
    ONE_TIME = "one_time"
    MONTHLY_AUTOPAY = "monthly_autopay"
    YEARLY = "yearly"


class ModelTier(StrEnum):
    """Which models a plan's agents run on (model names are in docs/BOARD.md)."""

    FREE = "free"  # Groq free tier
    BETTER = "better"  # better models: the Starter and Growth boards
    PREMIUM = "premium"  # best models: Pro
    # Pro after its premium sessions for the month are used (WhenUsedUp.UNLIMITED_STANDARD). No
    # plan has it as its own tier: the boardroom switches to it (docs/ANSWERS.md, row 143).
    STANDARD = "standard"


class Refill(StrEnum):
    """When a plan's allowances come back."""

    DAILY = "daily"  # midnight India time
    WEEKLY = "weekly"  # Monday 00:00 India time
    NEVER = "never"  # one-time packs: everything at once, nothing refills
    MONTHLY = "monthly"  # on the billing date


class WhenUsedUp(StrEnum):
    """What happens when a plan's board sessions run out."""

    WAIT_FOR_REFILL = "wait_for_refill"
    BUY_TOKEN = "buy_token"  # noqa: S105 (a menu choice, not a password)
    UNLIMITED_STANDARD = "unlimited_standard"  # sessions never stop, on standard models


class Plan(BaseModel):
    """One plan. Counts are per refill period (`refill`)."""

    model_config = ConfigDict(frozen=True)

    id: PlanId
    name: str
    label: str | None  # the tag on the plan card, for example "MVP stage"
    price_inr: int
    billing: Billing
    agents: tuple[AgentRole, ...]  # always includes the Strategist
    models: ModelTier
    refill: Refill
    board_sessions: int
    when_used_up: WhenUsedUp
    deep_research: int
    calls: int
    ad_images: int
    seats: int
    # Unused premium sessions added to the next month (one month only, no stacking;
    # docs/ANSWERS.md, row 144). 0: nothing carries over.
    carry_over_sessions: int
    expires_after_months: int | None  # plans paid once (packs and yearly); None: no fixed end
    expires_after_extra_days: int = 0  # added to expires_after_months (Growth: 3 months + 15 days)
    # Free months already counted in expires_after_months (Pro yearly: 12 paid + 1 free = 13).
    free_months: int = 0
    # Round 2: agents see each other's findings and answer once more. Costs one more model call
    # per agent, so only paid plans have it (docs/ANSWERS.md, row 51).
    discussion_round: bool = False
    # The founder may upload their own files to the knowledge base: paid plans only (ANSWERS 107).
    document_upload: bool = False
    extras: tuple[str, ...] = ()
    # What this plan adds to the plan before it (display text from the pricing PDF). Most of these
    # services are not built yet.
    services: tuple[str, ...] = ()


class TokenType(StrEnum):
    FREE_BOARD = "free_board"
    STARTER_BOARD = "starter_board"
    GROWTH_BOARD = "growth_board"
    PRO_BOARD = "pro_board"


class Token(BaseModel):
    """1 token = 1 board session of its type, bought once (never autopay)."""

    model_config = ConfigDict(frozen=True)

    id: TokenType
    name: str
    price_inr: int
    # Price of a bundle of `token_bundle_size` tokens (Catalogue). Can have paise, so Decimal
    # (CLAUDE.md rule 25; docs/ANSWERS.md, row 64).
    bundle_price_inr: Decimal
    runs: PlanId  # the board it runs: this plan's agents and models
    valid_months: int


class Catalogue(BaseModel):
    """GET /api/plans. ``draft`` stays true until Disha confirms every value."""

    draft: bool
    plans: list[Plan]
    tokens: list[Token]
    token_bundle_size: int
    extra_call_inr: int
    extra_call_promo_inr: int
