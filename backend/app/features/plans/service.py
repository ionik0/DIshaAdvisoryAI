"""Plans: the only entry point other features may call.

The boardroom asks which agents a founder's plan allows (CLAUDE.md rule 18) and checks the
Strategist's picks with check_board() before running any agent (rule 30). Until billing exists,
every founder is on the Free plan (current_plan()).
"""

from __future__ import annotations

from collections.abc import Sequence

from app.features.plans.config import (
    DRAFT,
    EXTRA_CALL_INR,
    EXTRA_CALL_PROMO_INR,
    PLANS,
    TOKEN_BUNDLE_SIZE,
    TOKENS,
)
from app.features.plans.models import AgentRole, Catalogue, ModelTier, Plan, PlanId

__all__ = [
    "AgentRole",
    "Catalogue",
    "ModelTier",
    "Plan",
    "PlanId",
    "PlanRuleError",
    "UnknownPlanError",
    "allowed_agents",
    "catalogue",
    "check_board",
    "current_plan",
    "get_plan",
]

# Built once at import (rule 34): finding a plan is a dict lookup; the catalogue never changes.
_BY_ID: dict[PlanId, Plan] = {plan.id: plan for plan in PLANS}
_CATALOGUE = Catalogue(
    draft=DRAFT,
    plans=list(PLANS),
    tokens=list(TOKENS),
    token_bundle_size=TOKEN_BUNDLE_SIZE,
    extra_call_inr=EXTRA_CALL_INR,
    extra_call_promo_inr=EXTRA_CALL_PROMO_INR,
)


class UnknownPlanError(LookupError):
    """No plan has this id."""


class PlanRuleError(ValueError):
    """The Strategist's picks break the plan's rules."""


def catalogue() -> Catalogue:
    """Every plan and token, for the Plans page."""
    return _CATALOGUE


def get_plan(plan_id: str) -> Plan:
    """One plan, or UnknownPlanError."""
    try:
        return _BY_ID[PlanId(plan_id)]
    except ValueError as exc:
        raise UnknownPlanError(f"Unknown plan: {plan_id}") from exc


def current_plan(user_id: str) -> Plan:
    """The founder's plan. Everyone is on Free until billing records purchases."""
    return _BY_ID[PlanId.FREE]


def allowed_agents(plan_id: str) -> tuple[AgentRole, ...]:
    """Agents the Strategist may use on this plan (the Strategist included)."""
    return get_plan(plan_id).agents


def check_board(plan_id: str, executives: Sequence[AgentRole]) -> None:
    """Raise PlanRuleError if the Strategist's picks break the plan's rules.

    ``executives`` lists the agents picked for one question, without the Strategist (always there).
    An empty list is allowed: the Strategist can answer or ask a clarifying question alone.
    """
    plan = get_plan(plan_id)
    # 1. The Strategist is never listed.
    if AgentRole.STRATEGIST in executives:
        raise PlanRuleError("The Strategist is always present. Do not list it.")
    # 2. Each executive at most once.
    if len(set(executives)) != len(executives):
        raise PlanRuleError("Each executive can be picked only once per question.")
    # 3. Only agents this plan allows.
    allowed = set(plan.agents)
    not_allowed = sorted({role.value for role in executives if role not in allowed})
    if not_allowed:
        raise PlanRuleError(f"Not on the {plan.name} plan: {', '.join(not_allowed)}.")
