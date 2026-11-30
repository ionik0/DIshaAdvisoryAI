"""Stages: the only entry point other features may call.

Other features use this to check which agents a business's stage allows (rule 18) and whether the
numbers on the New Business form fit the chosen stage (a soft warning, never a block).
"""

from __future__ import annotations

from collections.abc import Sequence

from app.features.stages.config import STAGES
from app.features.stages.models import (
    AgentRole,
    Debate,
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
    "FitInput",
    "FitResult",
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
]

_BY_ID: dict[StageId, Stage] = {stage.id: stage for stage in STAGES}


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


def _require_deep(stage: Stage) -> None:
    if not stage.deep_mode:
        raise StageRuleError(f"Deep mode is not available in {stage.name}.")


def allowed_agents(stage_id: int, deep: bool = False) -> tuple[AgentRole, ...]:
    """Agents the Strategist may use in this stage. Deep mode adds the Arguer (Scaling only)."""
    stage = get_stage(stage_id)
    if deep:
        _require_deep(stage)
        return (*stage.agents, AgentRole.ARGUER)
    return stage.agents


def max_agents(stage_id: int, deep: bool = False) -> int:
    """Most agents one question may use, Strategist included."""
    stage = get_stage(stage_id)
    if deep:
        _require_deep(stage)
        assert stage.max_agents_deep is not None
        return stage.max_agents_deep
    return stage.max_agents


def check_plan(stage_id: int, executives: Sequence[AgentRole], deep: bool = False) -> None:
    """Raise ``StageRuleError`` if the Strategist's picks break the stage's rules.

    ``executives`` lists the agents picked for one question, without the Strategist (always there).
    In Deep mode each Arguer is paired with one picked executive, so ``ARGUER`` may repeat.
    An empty list is allowed: the Strategist can answer or ask a clarifying question alone.
    """
    allowed = set(allowed_agents(stage_id, deep))
    if AgentRole.STRATEGIST in executives:
        raise StageRuleError("The Strategist is always present. Do not list it.")

    picked = [role for role in executives if role is not AgentRole.ARGUER]
    arguers = len(executives) - len(picked)

    if len(set(picked)) != len(picked):
        raise StageRuleError("Each executive can be picked only once per question.")
    not_allowed = sorted({role.value for role in executives if role not in allowed})
    if not_allowed:
        stage = get_stage(stage_id)
        raise StageRuleError(f"Not allowed in {stage.name}: {', '.join(not_allowed)}.")
    if arguers > len(picked):
        raise StageRuleError("Each Arguer must be paired with one picked executive.")

    limit = max_agents(stage_id, deep)
    if 1 + len(executives) > limit:
        raise StageRuleError(f"Too many agents: {1 + len(executives)} picked, limit is {limit}.")


def _indian(number: int) -> str:
    """Group digits the Indian way: 2500000 -> 25,00,000."""
    digits = str(number)
    if len(digits) <= 3:
        return digits
    head, tail = digits[:-3], digits[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups) + "," + tail


def _show(value: int, money: bool) -> str:
    return ("₹" if money else "") + _indian(value)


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
