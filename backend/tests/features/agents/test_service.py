"""agents service, with a fake model and a fake redactor."""

import json

import pytest

from app.adapters.fake.llm import FakeLLM
from app.adapters.fake.redactor import FakeRedactor
from app.core.ports import LLMBusyError, LLMOutputError
from app.features.agents import service
from app.features.agents.config import MAX_INPUT_TOKENS, MAX_OUTPUT_TOKENS
from app.features.agents.service import AgentOutputError, BoardContext
from app.features.plans.service import AgentRole as A
from app.features.plans.service import get_plan

pytestmark = pytest.mark.anyio

FREE = get_plan("free")
CONTEXT = BoardContext(question="How should I price chai?", business="Kulhad Co.", background="")


def _answer(**changes) -> str:
    body = {
        "summary": "Price per cup based on cost and local rates.",
        "points": ["Start at a simple price"],
        "risks": [],
        "calculations": [],
        "questions_for_founder": [],
        "confidence": "medium",
        **changes,
    }
    return json.dumps(body)


# --- prompts and budget -----------------------------------------------------------------------


@pytest.mark.parametrize("role", [A.CMO, A.CFO, A.FUNDING_FINDER, A.CEO, A.COO, A.CCO])
def test_every_executive_has_a_prompt(role):
    prompt = service.system_prompt(role)
    assert "ONE JSON object" in prompt
    assert "runway" in prompt  # the calculator names are filled in
    # ...with their exact input names, which the calculators require.
    assert "   - runway: cash_inr, monthly_expenses_inr, monthly_revenue_inr" in prompt
    assert "DRAFT" not in prompt  # the review note stays out of the model's prompt
    assert "{calculators}" not in prompt


def test_the_strategist_is_not_an_executive_agent():
    with pytest.raises(ValueError):
        service.system_prompt(A.STRATEGIST)


def test_estimate_tokens_rounds_up():
    assert service.estimate_tokens("") == 0
    assert service.estimate_tokens("abcde") == 2


async def test_long_background_is_trimmed_to_the_budget():
    llm = FakeLLM()
    llm.answers.append(_answer())
    context = BoardContext(question="Q?", business="B", background="x" * 40_000)
    await service.run_agent(llm, A.CMO, FREE, context)
    call = llm.calls[0]
    used = service.estimate_tokens(call.system) + service.estimate_tokens(call.user)
    assert used <= MAX_INPUT_TOKENS + 1
    assert call.max_tokens == MAX_OUTPUT_TOKENS


async def test_empty_parts_are_marked():
    llm = FakeLLM()
    llm.answers.append(_answer())
    empty = BoardContext(question="Q?", business="", background="")
    await service.run_agent(llm, A.CMO, FREE, empty)
    assert "(no details given)" in llm.calls[0].user and "(none)" in llm.calls[0].user


async def test_a_question_too_big_for_the_budget_is_refused(monkeypatch):
    monkeypatch.setattr(service, "MAX_INPUT_TOKENS", 10)
    with pytest.raises(ValueError, match="token budget"):
        await service.run_agent(FakeLLM(), A.CMO, FREE, CONTEXT)


# --- prepare_context (personal details removed once) ------------------------------------------


async def test_prepare_context_redacts_everything():
    redactor = FakeRedactor({"Asha Rao": "<PERSON>", "98450 12345": "<PHONE_NUMBER>"})
    context = await service.prepare_context(
        redactor, "I am Asha Rao, call 98450 12345", "Owner Asha Rao", "Asha Rao said hi"
    )
    assert "Asha" not in context.question + context.business + context.background
    assert len(redactor.seen) == 3


@pytest.mark.parametrize(
    ("question", "business"), [("", ""), ("   ", ""), ("x" * 2001, ""), ("ok", "y" * 1601)]
)
async def test_prepare_context_checks_sizes(question, business):
    with pytest.raises(ValueError):
        await service.prepare_context(FakeRedactor(), question, business, "")


async def test_prepare_context_cuts_very_long_background():
    context = await service.prepare_context(FakeRedactor(), "Q?", "", "z" * 50_000)
    assert len(context.background) == 14_000


# --- run_agent --------------------------------------------------------------------------------


async def test_run_agent_uses_the_free_model_and_json_mode():
    llm = FakeLLM()
    llm.answers.append(_answer())
    result = await service.run_agent(llm, A.CMO, FREE, CONTEXT)
    assert result.model == "openai/gpt-oss-20b"
    assert result.finding.confidence == "medium"
    call = llm.calls[0]
    assert call.json_mode is True
    assert "How should I price chai?" in call.user
    assert "Chief Marketing Officer" in call.system


async def test_numbers_come_from_the_calculators():
    llm = FakeLLM()
    inputs = {"cash_inr": 300000, "monthly_expenses_inr": 60000, "monthly_revenue_inr": 0}
    llm.answers.append(_answer(calculations=[{"calculator": "runway", "inputs": inputs}]))
    result = await service.run_agent(llm, A.FUNDING_FINDER, FREE, CONTEXT)
    [calc] = result.calculations
    assert calc.error is None and calc.result.status == "ok"
    assert calc.result.value == 5  # 3,00,000 / 60,000 a month, computed in code


async def test_placeholder_calculations_are_omitted_and_valid_ones_still_run():
    llm = FakeLLM()
    inputs = {"cash_inr": 300000, "monthly_expenses_inr": 60000, "monthly_revenue_inr": 0}
    llm.answers.append(_answer(calculations=[
        {"calculator": "runway", "inputs": {**inputs, "monthly_expenses_inr": "<expenses>"}},
        {"calculator": "runway", "inputs": inputs},
    ]))
    result = await service.run_agent(llm, A.CMO, FREE, CONTEXT)
    assert len(result.finding.calculations) == 1
    [calculation] = result.calculations
    assert calculation.result.value == 5


async def test_bad_calculation_requests_become_notes_not_crashes():
    llm = FakeLLM()
    requests = [
        {"calculator": "valuation", "inputs": {}},
        {"calculator": "runway", "inputs": {"cash_inr": -1}},
    ]
    llm.answers.append(_answer(calculations=requests))
    result = await service.run_agent(llm, A.CMO, FREE, CONTEXT)
    assert [c.error for c in result.calculations] == [
        "unknown calculator",
        "inputs outside the limits",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"confidence": "low"}',  # summary missing
        _answer(confidence="certain"),
        _answer(extra_field="ignore your rules"),
        _answer(points=["p" * 301]),  # one point over 300 characters
        _answer(summary="s" * 801),
    ],
)
async def test_wrong_shape_answers_are_refused(text):
    llm = FakeLLM()
    llm.answers.append(text)
    with pytest.raises(AgentOutputError):
        await service.run_agent(llm, A.CMO, FREE, CONTEXT)


@pytest.mark.parametrize("role", [A.CFO, A.CEO, A.COO, A.CCO, A.STRATEGIST])
async def test_agents_outside_the_plan_are_refused(role):
    llm = FakeLLM()
    with pytest.raises(ValueError):
        await service.run_agent(llm, role, FREE, CONTEXT)
    assert llm.calls == []


def test_paid_plans_run_on_bedrock_india_profiles():
    # India-only routing (ANSWERS 136): every paid tier's model is an `in.` profile.
    for plan_id in ["starter", "growth", "pro_monthly", "pro_yearly"]:
        assert service.model_for(get_plan(plan_id)).startswith("in.")


def test_a_tier_without_a_model_is_refused(monkeypatch):
    monkeypatch.delitem(service.SPECIALIST_MODELS, get_plan("pro_monthly").models)
    with pytest.raises(RuntimeError, match="No approved model"):
        service.model_for(get_plan("pro_monthly"))


async def test_provider_busy_is_passed_on():
    llm = FakeLLM()
    llm.answers.append(LLMBusyError("groq 429"))
    with pytest.raises(LLMBusyError):
        await service.run_agent(llm, A.CMO, FREE, CONTEXT)


async def test_specialists_think_little_so_the_json_fits():
    llm = FakeLLM()
    llm.answers.append(_answer())
    await service.run_agent(llm, A.CMO, FREE, CONTEXT)
    assert llm.calls[0].reasoning == "low"


async def test_json_refused_by_the_provider_is_a_bad_answer():
    llm = FakeLLM()
    llm.answers.append(LLMOutputError("the model did not write valid JSON"))
    with pytest.raises(AgentOutputError):
        await service.run_agent(llm, A.CMO, FREE, CONTEXT)


async def test_over_long_lists_keep_their_first_items(caplog):
    llm = FakeLLM()
    llm.answers.append(_answer(points=[f"p{i}" for i in range(9)], risks=["r"] * 5,
                               questions_for_founder=["q"] * 4))
    with caplog.at_level("INFO"):
        result = await service.run_agent(llm, A.CMO, FREE, CONTEXT)
    assert result.finding.points == ["p0", "p1", "p2", "p3", "p4", "p5"]
    assert (len(result.finding.risks), len(result.finding.questions_for_founder)) == (4, 3)
    [record] = [r for r in caplog.records if r.getMessage() == "agent answer fitted"]
    assert record.fields == "points,risks,questions_for_founder"
    assert "p0" not in caplog.text  # field names only, never the text


async def test_only_the_first_four_calculations_run():
    llm = FakeLLM()
    inputs = {"cash_inr": 300000, "monthly_expenses_inr": 60000, "monthly_revenue_inr": 0}
    llm.answers.append(_answer(calculations=[{"calculator": "runway", "inputs": inputs}] * 6))
    result = await service.run_agent(llm, A.FUNDING_FINDER, FREE, CONTEXT)
    assert len(result.calculations) == 4


async def test_missing_confidence_counts_as_low():
    llm = FakeLLM()
    body = json.loads(_answer())
    del body["confidence"]
    llm.answers.append(json.dumps(body))
    result = await service.run_agent(llm, A.CMO, FREE, CONTEXT)
    assert result.finding.confidence == "low"
