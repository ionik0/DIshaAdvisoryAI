"""The model router: "in." models go to Bedrock, the rest to Groq, a missing provider is 503."""

import logging

import pytest

from app.adapters.fake.llm import FakeLLM
from app.adapters.router.llm import ModelRouter
from app.core.ports import LLMBusyError

pytestmark = pytest.mark.anyio

PAID = "in.anthropic.claude-sonnet-5"
FREE = "openai/gpt-oss-20b"


async def _ask(router: ModelRouter, model: str):
    return await router.complete(model, "system", "secret question", 100, json_mode=True)


async def test_india_profiles_go_to_bedrock_and_the_rest_to_groq():
    groq, bedrock = FakeLLM(), FakeLLM()
    router = ModelRouter(groq, bedrock)

    paid_reply = await _ask(router, PAID)
    free_reply = await _ask(router, FREE)

    assert [call.model for call in bedrock.calls] == [PAID]
    assert [call.model for call in groq.calls] == [FREE]
    assert (paid_reply.model, free_reply.model) == (PAID, FREE)


async def test_the_call_is_passed_on_unchanged():
    bedrock = FakeLLM()
    router = ModelRouter(FakeLLM(), bedrock)
    await router.complete(PAID, "sys", "user text", 321, json_mode=False, reasoning="high")
    [call] = bedrock.calls
    assert (call.system, call.user, call.max_tokens, call.json_mode, call.reasoning) == (
        "sys", "user text", 321, False, "high"
    )


async def test_a_model_that_only_looks_similar_stays_on_groq():
    # Only the exact "in." prefix means Bedrock; "india..." or "us.in." are not India profiles.
    groq, bedrock = FakeLLM(), FakeLLM()
    router = ModelRouter(groq, bedrock)
    for model in ["india-model", "us.in.model", "IN.model"]:
        await _ask(router, model)
    assert bedrock.calls == [] and len(groq.calls) == 3


@pytest.mark.parametrize(("model", "missing"), [(PAID, "bedrock"), (FREE, "groq")])
async def test_a_provider_that_is_not_set_up_is_busy_and_nothing_is_called(
    model, missing, caplog
):
    other = FakeLLM()
    if missing == "bedrock":
        router = ModelRouter(groq=other, bedrock=None)
    else:
        router = ModelRouter(groq=None, bedrock=other)
    with pytest.raises(LLMBusyError):
        await _ask(router, model)
    assert other.calls == []
    [warning] = [r for r in caplog.records if r.getMessage() == "model provider not set up"]
    assert warning.levelno == logging.WARNING and warning.provider == missing
    assert "secret question" not in caplog.text  # the prompt is never logged


async def test_close_closes_both():
    groq, bedrock = FakeLLM(), FakeLLM()
    await ModelRouter(groq, bedrock).close()
    assert groq.closed and bedrock.closed


async def test_close_skips_a_provider_that_is_not_set_up():
    groq = FakeLLM()
    await ModelRouter(groq, None).close()
    assert groq.closed
    bedrock = FakeLLM()
    await ModelRouter(None, bedrock).close()
    assert bedrock.closed
