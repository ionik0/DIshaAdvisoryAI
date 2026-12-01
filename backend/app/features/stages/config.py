"""The stage -> agents table. Single source of truth (docs/BOARD.md, rule 18).

The orchestrator reads it through ``service.py`` and the frontend reads it from ``GET /api/stages``.
Change it only together with docs/BOARD.md.
"""

from __future__ import annotations

from app.features.stages.models import AgentRole, Debate, DeepMode, Range, Stage, StageId

LAKH = 100_000

STAGES: tuple[Stage, ...] = (
    Stage(
        id=StageId.IDEATION,
        key="ideation",
        name="Ideation",
        capital_inr=Range(min=0, max=10 * LAKH),
        team_size=Range(min=1, max=5),
        users=Range(min=0, max=100),
        users_are_paying=False,
        agents=(AgentRole.STRATEGIST, AgentRole.CMO, AgentRole.FUNDING_FINDER),
        max_agents=3,
        debate=Debate.NONE,
        agent_modes={AgentRole.CMO: "market_research"},
    ),
    Stage(
        id=StageId.MVP,
        key="mvp",
        name="MVP / Validation",
        capital_inr=Range(min=0, max=25 * LAKH),
        team_size=Range(min=2, max=10),
        users=Range(min=100, max=5_000),
        users_are_paying=False,
        agents=(AgentRole.STRATEGIST, AgentRole.CMO, AgentRole.CFO, AgentRole.FUNDING_FINDER),
        max_agents=4,
        debate=Debate.NONE,
    ),
    Stage(
        id=StageId.EARLY_TRACTION,
        key="early_traction",
        name="Early Traction",
        capital_inr=Range(min=1),
        team_size=Range(min=10, max=50),
        users=Range(min=5_000, max=1 * LAKH),
        users_are_paying=True,
        agents=(
            AgentRole.STRATEGIST,
            AgentRole.CEO,
            AgentRole.CFO,
            AgentRole.COO,
            AgentRole.CMO,
            AgentRole.CCO,
        ),
        max_agents=6,
        debate=Debate.CROSS_CHECK,
    ),
    Stage(
        id=StageId.SCALING,
        key="scaling",
        name="Scaling",
        capital_inr=Range(min=1),
        team_size=Range(min=50),
        users=Range(min=1 * LAKH),
        users_are_paying=True,
        agents=(
            AgentRole.STRATEGIST,
            AgentRole.CEO,
            AgentRole.CFO,
            AgentRole.COO,
            AgentRole.CMO,
            AgentRole.CCO,
        ),
        max_agents=6,
        debate=Debate.CROSS_CHECK,
        deep=DeepMode(max_agents=11, debate=Debate.ARGUER_PAIRS),
    ),
)
