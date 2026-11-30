"""The stage table must match docs/BOARD.md exactly."""

from app.features.stages.service import AgentRole as A
from app.features.stages.service import Debate, StageId, list_stages


def test_four_stages_in_order():
    assert [s.id for s in list_stages()] == [1, 2, 3, 4]
    assert [s.key for s in list_stages()] == ["ideation", "mvp", "early_traction", "scaling"]


def test_agents_per_stage():
    stages = list_stages()
    assert set(stages[0].agents) == {A.STRATEGIST, A.CMO, A.FUNDING_FINDER}
    assert set(stages[1].agents) == {A.STRATEGIST, A.CMO, A.CFO, A.FUNDING_FINDER}
    six = {A.STRATEGIST, A.CEO, A.CFO, A.COO, A.CMO, A.CCO}
    assert set(stages[2].agents) == six
    assert set(stages[3].agents) == six


def test_every_stage_has_strategist_and_no_arguer():
    for stage in list_stages():
        assert stage.agents[0] is A.STRATEGIST
        assert A.ARGUER not in stage.agents
        assert len(set(stage.agents)) == len(stage.agents)


def test_max_agents_and_debate():
    stages = list_stages()
    assert [s.max_agents for s in stages] == [3, 4, 6, 6]
    assert [s.debate for s in stages] == [
        Debate.NONE,
        Debate.NONE,
        Debate.CROSS_CHECK,
        Debate.CROSS_CHECK,
    ]


def test_deep_mode_only_in_scaling():
    deep = [s for s in list_stages() if s.deep_mode]
    assert [s.id for s in deep] == [StageId.SCALING]
    scaling = deep[0]
    assert scaling.debate_deep is Debate.ARGUER_PAIRS
    executives = len(scaling.agents) - 1
    assert scaling.max_agents_deep == 1 + 2 * executives == 11
    for stage in list_stages():
        if not stage.deep_mode:
            assert stage.max_agents_deep is None and stage.debate_deep is None


def test_ideation_cmo_is_market_research():
    assert list_stages()[0].agent_modes == {A.CMO: "market_research"}


def test_users_are_paying_from_stage_3():
    assert [s.users_are_paying for s in list_stages()] == [False, False, True, True]
