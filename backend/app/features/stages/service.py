"""Stages: the only entry point other features may call.

Other features use this to check which agents a business's stage allows (rule 18) and whether the
numbers on the New Business form fit the chosen stage (a soft warning, never a block).
"""

from __future__ import annotations

from collections.abc import Sequence

from app.core.db import DbName
from app.core.formatting import group_indian, inr
from app.features.stages.config import STAGES
from app.features.stages.models import (
    AgentRole,
    Debate,
    DeepMode,
    FitInput,
    FitResult,
    FitWarning,
    Range,
    Stage,
    StageId,
)

__all__ = [
    "AgentRole",
    "Debate",
    "DeepMode",
    "FitInput",
    "FitResult",
    "FitWarning",
    "Stage",
    "StageId",
    "StageRuleError",
    "UnknownStageError",
    "allowed_agents",
    "check_fit",
    "check_plan",
    "get_stage",
    "list_stages",
    "max_agents",
    "stage_db",
]

# Lookup table built once at import: finding a stage is a dict lookup, not a search.
_BY_ID: dict[StageId, Stage] = {stage.id: stage for stage in STAGES}

# The logical database that holds each stage's sessions (docs/DATA_MODEL.md, "Routing").
_STAGE_DB: dict[StageId, DbName] = {
    StageId.IDEATION: "stage1",
    StageId.MVP: "stage2",
    StageId.EARLY_TRACTION: "stage3",
    StageId.SCALING: "stage4",
}


class UnknownStageError(LookupError):
    """No stage has this id."""


class StageRuleError(ValueError):
    """A request breaks the stage's rules (agent not allowed, too many agents, Deep mode)."""


def list_stages() -> tuple[Stage, ...]:
    """All stages, in order 1 to 4."""
    return STAGES


def get_stage(stage_id: int) -> Stage:
    """Return one stage, or raise ``UnknownStageError``."""
    try:
        return _BY_ID[StageId(stage_id)]
    except ValueError as exc:
        raise UnknownStageError(f"Unknown stage: {stage_id}") from exc


def stage_db(stage_id: int) -> DbName:
    """The logical database for this stage's sessions, such as "stage2" for MVP."""
    return _STAGE_DB[get_stage(stage_id).id]


def _deep_mode(stage: Stage) -> DeepMode:
    """The stage's Deep mode settings, or ``StageRuleError`` if it has none."""
    if stage.deep is None:
        raise StageRuleError(f"Deep mode is not available in {stage.name}.")
    return stage.deep


def allowed_agents(stage_id: int, deep: bool = False) -> tuple[AgentRole, ...]:
    """Agents the Strategist may use in this stage. Deep mode adds the Arguer (Scaling only)."""
    stage = get_stage(stage_id)
    if deep:
        _deep_mode(stage)
        return (*stage.agents, AgentRole.ARGUER)
    return stage.agents


def max_agents(stage_id: int, deep: bool = False) -> int:
    """Most agents one question may use, Strategist included."""
    stage = get_stage(stage_id)
    return _deep_mode(stage).max_agents if deep else stage.max_agents


def check_plan(stage_id: int, executives: Sequence[AgentRole], deep: bool = False) -> None:
    """Raise ``StageRuleError`` if the Strategist's picks break the stage's rules.

    ``executives`` lists the agents picked for one question, without the Strategist (always there).
    In Deep mode each Arguer is paired with one picked executive, so ``ARGUER`` may repeat.
    An empty list is allowed: the Strategist can answer or ask a clarifying question alone.
    """
    stage = get_stage(stage_id)
    allowed = set(allowed_agents(stage_id, deep))  # also refuses Deep mode outside Scaling
    limit = max_agents(stage_id, deep)
    picked = [role for role in executives if role is not AgentRole.ARGUER]
    arguers = len(executives) - len(picked)

    # 1. The Strategist is never listed.
    if AgentRole.STRATEGIST in executives:
        raise StageRuleError("The Strategist is always present. Do not list it.")
    # 2. Each executive at most once.
    if len(set(picked)) != len(picked):
        raise StageRuleError("Each executive can be picked only once per question.")
    # 3. Only agents this stage allows.
    not_allowed = sorted({role.value for role in executives if role not in allowed})
    if not_allowed:
        raise StageRuleError(f"Not allowed in {stage.name}: {', '.join(not_allowed)}.")
    # 4. Every Arguer pairs with a picked executive.
    if arguers > len(picked):
        raise StageRuleError("Each Arguer must be paired with one picked executive.")
    # 5. Within the stage's limit, counting the Strategist.
    if 1 + len(executives) > limit:
        raise StageRuleError(f"Too many agents: {1 + len(executives)} picked, limit is {limit}.")


def _show(value: int, money: bool) -> str:
    return inr(value) if money else group_indian(value)


def _describe(expected: Range, money: bool) -> str:
    if expected.max is None:
        return f"{_show(expected.min, money)} or more"
    return f"{_show(expected.min, money)} to {_show(expected.max, money)}"


def check_fit(stage_id: int, numbers: FitInput) -> FitResult:
    """Compare the form's numbers with the stage's usual ranges. Never blocks the founder."""
    stage = get_stage(stage_id)
    if stage.users_are_paying:
        users_check = ("paying_users", "Paying users", numbers.paying_users)
    else:
        users_check = ("users", "Users", numbers.users)
    checks = [
        ("capital_inr", "Capital", numbers.capital_inr, stage.capital_inr, True),
        ("team_size", "Team size", numbers.team_size, stage.team_size, False),
        (*users_check, stage.users, False),
    ]

    warnings: list[FitWarning] = []
    for field, label, value, expected, money in checks:
        if value is None or expected.contains(value):
            continue
        side = "below" if value < expected.min else "above"
        warnings.append(
            FitWarning(
                field=field,
                value=value,
                expected=expected,
                message=(
                    f"{label} {_show(value, money)} is {side} the usual range for {stage.name} "
                    f"({_describe(expected, money)}). You can still continue."
                ),
            )
        )
    return FitResult(stage=stage.id, fits=not warnings, warnings=warnings)
