"""Models for plans: what each plan gives a founder (agents, models, allowances)."""

from __future__ import annotations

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
    PRO_PACK = "pro_pack"
    PRO_MONTHLY = "pro_monthly"
    PRO_YEARLY = "pro_yearly"


class Billing(StrEnum):
    """How a plan is paid. Autopay only for monthly and yearly; never for packs or tokens."""

    NONE = "none"
    ONE_TIME = "one_time"
    MONTHLY_AUTOPAY = "monthly_autopay"
    YEARLY_AUTOPAY = "yearly_autopay"


class ModelTier(StrEnum):
    """Which models a plan's agents run on (model names are in docs/BOARD.md)."""

    FREE = "free"  # Groq free tier
    STARTER = "starter"  # better models for the Starter board
    PREMIUM = "premium"  # best models


class Refill(StrEnum):
    """When a plan's allowances come back."""

    WEEKLY = "weekly"
    NEVER = "never"  # one-time packs: everything at once, nothing refills
    MONTHLY = "monthly"  # on the billing date


class WhenUsedUp(StrEnum):
    """What happens when a plan's board sessions run out."""

    WAIT_FOR_REFILL = "wait_for_refill"
    BUY_TOKEN = "buy_token"  # noqa: S105 (a menu choice, not a password)
    UNLIMITED_STANDARD = "unlimited_standard"  # sessions never stop, on standard models


class Plan(BaseModel):
    """One plan. Counts are per refill period (`refill`); `None` means no fixed limit (fair use)."""

    model_config = ConfigDict(frozen=True)

    id: PlanId
    name: str
    price_inr: int
    billing: Billing
    agents: tuple[AgentRole, ...]  # always includes the Strategist
    models: ModelTier
    refill: Refill
    board_sessions: int
    when_used_up: WhenUsedUp
    deep_research: int
    quick_tasks: int | None
    calls: int
    seats: int
    carry_over_sessions: int  # unused premium sessions kept at refill
    expires_after_months: int | None  # one-time packs only
    # Round 2: agents see each other's findings and answer once more. Costs one more model call
    # per agent, so only paid plans have it (docs/ANSWERS.md, row 51).
    discussion_round: bool = False
    extras: tuple[str, ...] = ()


class TokenType(StrEnum):
    FREE_BOARD = "free_board"
    STARTER_BOARD = "starter_board"
    PRO_BOARD = "pro_board"


class Token(BaseModel):
    """1 token = 1 board session of its type, bought once (never autopay)."""

    model_config = ConfigDict(frozen=True)

    id: TokenType
    name: str
    price_inr: int
    runs: PlanId  # the board it runs: this plan's agents and models
    valid_months: int


class Catalogue(BaseModel):
    """GET /api/plans. ``draft`` stays true while values in the pricing PDF are "Suggested"."""

    draft: bool
    plans: list[Plan]
    tokens: list[Token]
    extra_call_inr: int
    extra_call_promo_inr: int
