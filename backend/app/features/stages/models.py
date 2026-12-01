"""Pydantic models for startup stages and the agents each stage allows."""

from __future__ import annotations

from enum import IntEnum, StrEnum

from pydantic import BaseModel, ConfigDict, Field

from app.core.models import InputModel


class StageId(IntEnum):
    """The four startup stages, numbered as the founder sees them."""

    IDEATION = 1
    MVP = 2
    EARLY_TRACTION = 3
    SCALING = 4


class AgentRole(StrEnum):
    """Every agent the boardroom can run."""

    STRATEGIST = "strategist"
    CMO = "cmo"
    CFO = "cfo"
    FUNDING_FINDER = "funding_finder"
    CEO = "ceo"
    COO = "coo"
    CCO = "cco"
    ARGUER = "arguer"


class Debate(StrEnum):
    """How agents check each other's findings before the verdict."""

    NONE = "none"  # the Strategist reviews alone
    CROSS_CHECK = "cross_check"  # one cross-check round
    ARGUER_PAIRS = "arguer_pairs"  # each executive paired with an Arguer, then a rebuttal


class Range(BaseModel):
    """Inclusive whole-number range. ``max=None`` means no upper limit."""

    model_config = ConfigDict(frozen=True)

    min: int = Field(ge=0)
    max: int | None = None

    def contains(self, value: int) -> bool:
        """True if ``value`` is inside the range."""
        return value >= self.min and (self.max is None or value <= self.max)


class DeepMode(BaseModel):
    """Deep mode settings. Only Scaling has them."""

    model_config = ConfigDict(frozen=True)

    max_agents: int  # Strategist included
    debate: Debate


class Stage(BaseModel):
    """One startup stage: what fits it and which agents it may use."""

    model_config = ConfigDict(frozen=True)

    id: StageId
    key: str
    name: str
    capital_inr: Range
    team_size: Range
    users: Range
    users_are_paying: bool  # stages 3 and 4 count paying users, not all users
    agents: tuple[AgentRole, ...]  # always includes the Strategist; never the Arguer
    max_agents: int  # per question, Strategist included
    debate: Debate
    deep: DeepMode | None = None  # None: Deep mode is not available in this stage
    agent_modes: dict[AgentRole, str] = Field(default_factory=dict)


class FitInput(InputModel):
    """Numbers from the New Business form. Missing numbers are not checked."""

    capital_inr: int | None = Field(default=None, ge=0, le=10**15)
    team_size: int | None = Field(default=None, ge=0, le=10_000_000)
    users: int | None = Field(default=None, ge=0, le=10**10)
    paying_users: int | None = Field(default=None, ge=0, le=10**10)


class FitWarning(BaseModel):
    """One number outside the usual range for the chosen stage."""

    field: str
    value: int
    expected: Range
    message: str


class FitResult(BaseModel):
    """Soft check result. The founder may continue even when ``fits`` is false."""

    stage: StageId
    fits: bool
    warnings: list[FitWarning]
