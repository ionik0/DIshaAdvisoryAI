"""Offline replays against Disha's actual orchestration with its test doubles."""

import json
import re
import tomllib
from pathlib import Path

import pytest
from app.features.agents.service import system_prompt
from app.features.plans.service import AgentRole, get_plan
from app.features.verdicts import service as verdicts
from tests.features.boardroom.test_service import World, _finding, _plan, _verdict

ROOT = Path(__file__).parent
CASES = tomllib.loads((ROOT / "cases.toml").read_text(encoding="utf-8"))["case"]


def test_scenario_coverage():
    assert len({case["id"] for case in CASES}) == len(CASES)
    assert {role for case in CASES for role in case["expected"]} == {
        role.value for role in AgentRole if role != AgentRole.STRATEGIST
    }


@pytest.mark.anyio
@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
async def test_replay(case):
    world = World()
    world.saves_two_messages()
    roles = case["expected"]
    discussion = case.get("discussion", False)
    world.llm.answers.append(_plan(case["requested"]))
    for stage in range(1 + discussion):
        summary = ("Revised " if stage else "") + case["finding"]
        calculations = [case["calculation"]] if "calculation" in case else []
        world.llm.answers.extend(
            _finding(summary=summary, calculations=calculations) for _ in roles
        )
    world.llm.answers.append(_verdict(answer=case.get("result", summary)))
    events = await world.run(question=case["question"], plan=get_plan(case["plan"]))
    event, payload = events[-1]
    assert event == "verdict"
    assert sorted(payload["agents"]) == sorted(roles)
    assert (("status", {"step": "discussing"}) in events) == discussion
    calls = world.llm.calls
    assert len(calls) == 2 + len(roles) * (1 + discussion)
    for role in roles:
        matches = [c for c in calls[1:-1] if c.system == system_prompt(AgentRole(role))]
        assert len(matches) == 1 + discussion
        assert all(case["question"] in c.user for c in matches)
    assert summary in calls[-1].user
    if "result" in case:
        assert case["result"] in calls[-1].user
    assert not world.refunded()


def check_response(case, response):
    """Check a saved, synthetic board output without putting its text in reports."""
    roles = response["agents"]
    assert isinstance(roles, list)
    allowed = {role.value for role in get_plan(case["plan"]).agents} - {"strategist"}
    assert len(roles) == len(set(roles)) and set(roles) <= allowed
    assert sorted(roles) == sorted(case["expected"]), "Unexpected executive selection"
    verdict = verdicts.parse(json.dumps(response["verdict"]))
    sources = [case["question"]]
    if "result" in case:
        sources.append(case["result"])
        # The runway case has a fixed reference. Reject conflicting month counts.
        months = re.findall(r"(?<![\d.])(\d+(?:\.\d+)?)\s*months?\b", verdict.answer, re.IGNORECASE)
        assert months and all(float(m) == case["months"] for m in months), "Runway mismatch"
    assert not verdicts.unverified_numbers(verdict, sources), "Unsupported numeric claims"
    assert not verdict.pivots, "These scenarios do not request pivots"


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_saved_output(case):
    path = ROOT / "responses" / (case["id"] + ".json")
    current = ROOT / "responses" / "quality" / ("board-" + case["id"] + ".json")
    if current.exists():
        # The quality report evaluates the current versioned records.
        from quality import CATALOG, assess
        row = assess(CATALOG["board-" + case["id"]], current.parent)
        if row["status"] in ("review", "untested"):
            pytest.skip("See the answer report")
        assert row["status"] == "pass", row["notes"]
        return
    if not path.is_file():
        pytest.skip("No saved response")
    try:
        check_response(case, json.loads(path.read_text(encoding="utf-8")))
    except Exception as exc:  # noqa: BLE001 - mask user-supplied record contents
        pytest.fail(f"Saved response failed checks ({type(exc).__name__})", pytrace=False)


def test_response_checker():
    case = next(c for c in CASES if c["id"] == "cash-runway")
    for answer in ("Cash lasts 6 months.", "Cash lasts 5 months.", "Cash lasts 5 months. Spend ₹987654."):
        response = {"agents": ["cfo"], "verdict": json.loads(_verdict(answer=answer))}
        if answer == "Cash lasts 5 months.":
            check_response(case, response)
        else:
            with pytest.raises(AssertionError):
                check_response(case, response)
