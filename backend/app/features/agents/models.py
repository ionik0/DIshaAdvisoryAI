"""Models for the agents: what they receive and the strict JSON each one must answer with."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.features.agents.config import FINDING_LIST_LIMITS
from app.features.calculators.service import CalcResult
from app.features.plans.service import AgentRole

Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class Confidence(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class CalculationRequest(BaseModel):
    """A number the agent needs. Code computes it (rule 19); the model never does the maths."""

    model_config = ConfigDict(extra="forbid")

    calculator: str = Field(max_length=40)
    inputs: dict[str, Any] = Field(max_length=10)


class AgentFinding(BaseModel):
    """The only shape an agent may answer with. Anything else is rejected (rule 19, LLM05).

    service._fit_limits() cuts over-long lists first, so the list limits here are a backstop."""

    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=1, max_length=800)
    points: list[Short] = Field(default_factory=list, max_length=FINDING_LIST_LIMITS["points"])
    risks: list[Short] = Field(default_factory=list, max_length=FINDING_LIST_LIMITS["risks"])
    calculations: list[CalculationRequest] = Field(
        default_factory=list, max_length=FINDING_LIST_LIMITS["calculations"]
    )
    questions_for_founder: list[Short] = Field(
        default_factory=list, max_length=FINDING_LIST_LIMITS["questions_for_founder"]
    )
    confidence: Confidence


class Calculation(BaseModel):
    """A requested calculation and what happened: a result, or why it could not run."""

    request: CalculationRequest
    result: CalcResult | None
    error: str | None


class BoardContext(BaseModel):
    """What every agent in one session sees, with personal details already removed.

    Build it only with agents.service.prepare_context(), which runs the redactor once per
    session (rules 11 and 35)."""

    model_config = ConfigDict(frozen=True)

    question: str
    business: str
    background: str


class AgentResult(BaseModel):
    """One agent's work for the Strategist (never shown to the founder directly)."""

    role: AgentRole
    model: str
    finding: AgentFinding
    calculations: list[Calculation]
    input_tokens: int
    output_tokens: int
