import pytest

from app.features.stages import service
from app.features.stages.service import AgentRole as A
from app.features.stages.service import FitInput, StageRuleError, UnknownStageError

# --- lookups --------------------------------------------------------------------------------


def test_get_stage():
    assert service.get_stage(2).name == "MVP / Validation"


@pytest.mark.parametrize("bad", [0, 5, -1])
def test_unknown_stage(bad):
    with pytest.raises(UnknownStageError):
        service.get_stage(bad)


def test_allowed_agents_deep_adds_arguer_in_scaling():
    assert A.ARGUER in service.allowed_agents(4, deep=True)
    assert A.ARGUER not in service.allowed_agents(4)


@pytest.mark.parametrize("stage_id", [1, 2, 3])
def test_deep_mode_refused_before_scaling(stage_id):
    with pytest.raises(StageRuleError):
        service.allowed_agents(stage_id, deep=True)
    with pytest.raises(StageRuleError):
        service.max_agents(stage_id, deep=True)


def test_max_agents():
    assert service.max_agents(1) == 3
    assert service.max_agents(4) == 6
    assert service.max_agents(4, deep=True) == 11


# --- check_plan (rule 18) -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("stage_id", "executives", "deep"),
    [
        (1, [], False),
        (1, [A.CMO, A.FUNDING_FINDER], False),
        (2, [A.CMO, A.CFO, A.FUNDING_FINDER], False),
        (3, [A.CEO, A.CFO, A.COO, A.CMO, A.CCO], False),
        (4, [A.CFO], False),
        (4, [A.CEO, A.CFO, A.COO, A.CMO, A.CCO] + [A.ARGUER] * 5, True),
        (4, [A.CFO, A.ARGUER], True),
    ],
)
def test_valid_plans(stage_id, executives, deep):
    service.check_plan(stage_id, executives, deep)


@pytest.mark.parametrize(
    ("stage_id", "executives", "deep", "text"),
    [
        (1, [A.CEO], False, "Not allowed in Ideation: ceo"),
        (2, [A.CCO, A.COO], False, "Not allowed in MVP / Validation: cco, coo"),
        (3, [A.FUNDING_FINDER], False, "Not allowed in Early Traction"),
        (4, [A.CFO, A.ARGUER], False, "Not allowed in Scaling: arguer"),
        (1, [A.STRATEGIST], False, "always present"),
        (2, [A.CFO, A.CFO], False, "only once"),
        (4, [A.CFO, A.ARGUER, A.ARGUER], True, "paired"),
        (3, [A.CEO, A.CFO, A.COO, A.CMO, A.CCO, A.CEO], False, "only once"),
    ],
)
def test_invalid_plans(stage_id, executives, deep, text):
    with pytest.raises(StageRuleError, match=text):
        service.check_plan(stage_id, executives, deep)


def test_deep_plan_refused_before_scaling():
    with pytest.raises(StageRuleError, match="Deep mode"):
        service.check_plan(3, [A.CFO, A.ARGUER], deep=True)


def test_too_many_agents_is_refused(monkeypatch):
    # Today's table never lets a plan pass the other checks and still go over the limit, so this
    # safety net is tested with a stage whose limit is lower than its list of agents.
    mvp = service.get_stage(2)
    monkeypatch.setitem(service._BY_ID, mvp.id, mvp.model_copy(update={"max_agents": 2}))
    with pytest.raises(StageRuleError, match="Too many agents: 3 picked, limit is 2"):
        service.check_plan(2, [A.CMO, A.CFO])


# --- check_fit (soft warning) ---------------------------------------------------------------


def test_fit_inside_ranges():
    result = service.check_fit(1, FitInput(capital_inr=500_000, team_size=2, users=40))
    assert result.fits and result.warnings == []


def test_fit_missing_numbers_are_not_checked():
    assert service.check_fit(3, FitInput()).fits


def test_fit_warns_with_indian_number_format():
    result = service.check_fit(1, FitInput(capital_inr=2_500_000, team_size=12))
    assert not result.fits
    by_field = {w.field: w.message for w in result.warnings}
    assert by_field["capital_inr"] == (
        "Capital ₹25,00,000 is above the usual range for Ideation (₹0 to ₹10,00,000). "
        "You can still continue."
    )
    assert by_field["team_size"].startswith("Team size 12 is above")


def test_fit_below_range():
    result = service.check_fit(3, FitInput(team_size=4))
    assert result.warnings[0].message.startswith("Team size 4 is below")


def test_fit_stage_3_checks_paying_users_not_users():
    result = service.check_fit(3, FitInput(users=10, paying_users=20_000))
    assert result.fits
    result = service.check_fit(3, FitInput(paying_users=200))
    assert result.warnings[0].field == "paying_users"


def test_fit_scaling_has_no_upper_limit():
    result = service.check_fit(4, FitInput(team_size=5_000, paying_users=50_000_000))
    assert result.fits
    result = service.check_fit(4, FitInput(team_size=20))
    assert "(50 or more)" in result.warnings[0].message


def test_fit_stage_3_needs_some_capital():
    result = service.check_fit(3, FitInput(capital_inr=0))
    assert "(₹1 or more)" in result.warnings[0].message
