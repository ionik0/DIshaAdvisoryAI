"""verdicts: the strict shape, the number check, and saving."""

import json
import time

import pytest

from app.adapters.fake.database import FakeDatabase
from app.core.db import Databases
from app.features.agents.models import AgentFinding, AgentResult
from app.features.plans.service import AgentRole
from app.features.verdicts import numbers, service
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


# --- one step of arithmetic, worked out in code (ANSWERS 104) ---------------------------------

COSTS = ["Rent is Rs 15000 and other costs are Rs 25000. Price Rs 20 a cup, cost Rs 8 a cup.",
         "Break-even is 3,334 units a month. 3334 40000 20 8"]


@pytest.mark.parametrize(
    "text",
    [
        "Your fixed costs are ₹40,000 a month.",  # 15000 + 25000
        "Each cup leaves ₹12.",  # 20 - 8
        "Other costs are ₹10,000 more than rent.",  # 25000 - 15000
        "At break-even you take in ₹66,680.",  # 3334 x 20
        "That is about 111 cups a day.",  # 3334 / 30, rounded to nearest
        "Plan for 112 cups a day.",  # 3334 / 30, rounded up
        "Cost is 40% of the price.",  # 8 / 20 as a percentage
        "Rent is 37.5% of fixed costs.",  # 15000 / 40000 as a percentage
        "Fixed costs are ₹4,80,000 a year.",  # 40000 x 12
        "Rent is ₹500 a day.",  # 15000 / 30
        "That is ₹1,333.33 a day.",  # 40000 / 30, two decimals
    ],
)
def test_one_step_of_arithmetic_passes(text):
    assert unverified(text, COSTS) == []


@pytest.mark.parametrize(
    ("text", "bad"),
    [
        ("You need 2,700 customers.", "2700"),  # not one step from the sources
        ("Revenue of ₹1,23,456 is likely.", "123456"),  # made up
        ("Costs per day are ₹48,000.", "48000"),  # (15000 + 25000) x 1.2: two steps
    ],
)
def test_more_than_one_step_is_still_caught(text, bad):
    assert unverified(text, COSTS) == [bad]


def test_time_factors_are_never_combined_with_each_other():
    # 12 + 30 = 42 and 12 x 30 = 360: both are only time factors, so they prove nothing.
    assert unverified("A 42% margin over 360 days.", ["Price ₹40"]) == ["360", "42"]


def test_no_sources_means_no_sums():
    assert unverified("Rent of ₹50,000 a month.", ["no numbers here"]) == ["50000"]


def test_only_the_first_operands_are_combined():
    early = " ".join(str(1000 + n) for n in range(numbers.MAX_OPERANDS))
    sources = [early, "7777"]  # 7777 comes after the limit
    assert unverified("₹7,777 and ₹15,554.", sources) == ["15554"]  # 7777 x 2: not combined


def test_a_full_set_of_operands_is_checked_quickly():
    sources = [" ".join(str(1000 + 17 * n) for n in range(numbers.MAX_OPERANDS))]
    started = time.perf_counter()
    unverified("A made-up ₹98,76,543.", sources)
    assert time.perf_counter() - started < 2  # generous for slow test machines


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
