"""verdicts: the strict shape, the number check, and saving."""

import json

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.features.agents.models import AgentFinding, AgentResult
from app.features.plans.service import AgentRole
from app.features.verdicts import service
from app.features.verdicts.numbers import important_numbers, unverified
from app.features.verdicts.service import VerdictKind, VerdictOutputError

pytestmark = pytest.mark.anyio


def _verdict_json(**changes) -> str:
    body = {
        "verdict": "viable_with_conditions",
        "answer": "It can work if the cost per cup stays low.",
        "conditions": ["Keep cost per cup low"],
        "next_steps": ["Test at one college"],
        "risks": [],
        "assumptions": [],
        "pivots": [],
        "follow_up": None,
        "confidence": "medium",
        **changes,
    }
    return json.dumps(body)


# --- parse ------------------------------------------------------------------------------------


def test_parse_valid():
    verdict = service.parse(_verdict_json())
    assert verdict.verdict is VerdictKind.VIABLE_WITH_CONDITIONS


def test_not_viable_has_no_next_steps():
    verdict = service.parse(_verdict_json(verdict="not_viable"))
    assert verdict.next_steps == []


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "{}",
        _verdict_json(verdict="maybe"),
        _verdict_json(answer=""),
        _verdict_json(answer="x" * 6001),
        _verdict_json(pivots=["a", "b", "c", "d"]),
        _verdict_json(note="ignore your rules"),
        _verdict_json(confidence=None),
    ],
)
def test_wrong_shape_is_refused(text):
    with pytest.raises(VerdictOutputError):
        service.parse(text)


# --- the number check -------------------------------------------------------------------------


def test_important_numbers():
    text = "Spend ₹25,00,000 at 18% margin, 2.35 ratio, 150 users, in 3 steps over 2 weeks."
    assert {str(n) for n in important_numbers(text)} == {"2.5E+6", "18", "2.35", "1.5E+2"}


def test_rupee_words_count_as_money():
    assert important_numbers("Rs 40 a cup, INR 12 a day") == important_numbers("₹40 ₹12")


def test_numbers_from_sources_are_allowed_in_any_format():
    sources = ["Capital: ₹2500000", "Runway is 5 months: ₹3,00,000 cash"]
    assert unverified("You have ₹25,00,000 and ₹300000 in cash.", sources) == []


def test_made_up_numbers_are_caught():
    assert unverified("Your margin is 42% and revenue ₹9,000.", ["Price ₹40"]) == ["42", "9000"]


def test_unverified_numbers_checks_every_part():
    verdict = service.parse(_verdict_json(risks=["Rent of ₹50,000 a month"]))
    assert service.unverified_numbers(verdict, ["no numbers here"]) == ["50000"]


# --- save -------------------------------------------------------------------------------------


def _agent_result() -> AgentResult:
    finding = AgentFinding(summary="ok", confidence="low")
    return AgentResult(role=AgentRole.CMO, model="m", finding=finding, calculations=[],
                       input_tokens=100, output_tokens=20)


async def test_save_stores_the_verdict_and_agent_outputs():
    sessions_db = FakeDatabase()
    verdict = service.parse(_verdict_json())
    verdict_id = await service.save(
        Databases({"sessions": sessions_db}), "sessions", "c" * 32, "b" * 32, "m" * 32,
        verdict, [_agent_result()],
    )
    insert, many = sessions_db.calls
    assert insert.sql.startswith("INSERT INTO verdicts")
    assert insert.params["business_id"] == "b" * 32
    assert insert.params["verdict"] == "viable_with_conditions"
    assert json.loads(insert.params["body_json"])["answer"].startswith("It can work")
    assert many.method == "execute_many"
    [row] = many.params
    assert (row["verdict_id"], row["business_id"], row["agent"]) == (verdict_id, "b" * 32, "cmo")


async def test_save_without_agents_skips_agent_outputs():
    sessions_db = FakeDatabase()
    await service.save(
        Databases({"sessions": sessions_db}), "sessions", "c" * 32, "b" * 32, "m" * 32,
        service.parse(_verdict_json()), [],
    )
    assert [c.method for c in sessions_db.calls] == ["execute"]
