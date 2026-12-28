"""The Groq adapter against httpx's built-in mock transport: no network, no key."""

import json

import httpx
import pytest

from app.adapters.groq import llm as groq_module
from app.adapters.groq.llm import GroqLLM
from app.core.ports import LLMBusyError, LLMError, LLMOutputError
from app.core.retry import MAX_WAIT_S

pytestmark = pytest.mark.anyio

OK = {
    "choices": [{"message": {"content": '{"summary": "ok"}'}}],
    "usage": {"prompt_tokens": 120, "completion_tokens": 30},
}


def _llm(handler, monkeypatch, retries=2):
    sleeps = []

    async def no_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(groq_module.asyncio, "sleep", no_sleep)
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url="https://api.groq.test/openai/v1",
        headers={"Authorization": "Bearer gsk_test"},
    )
    return GroqLLM("gsk_test", "https://api.groq.test/openai/v1", 5, retries, client), sleeps


async def test_complete_sends_one_chat_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=OK)

    llm, _ = _llm(handler, monkeypatch)
    reply = await llm.complete("openai/gpt-oss-20b", "sys", "question", 1500, json_mode=True)

    assert (reply.text, reply.input_tokens, reply.output_tokens) == ('{"summary": "ok"}', 120, 30)
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/openai/v1/chat/completions"
    assert seen[0].headers["authorization"] == "Bearer gsk_test"
    assert body["model"] == "openai/gpt-oss-20b"
    assert body["max_completion_tokens"] == 1500
    assert body["response_format"] == {"type": "json_object"}
    assert [m["role"] for m in body["messages"]] == ["system", "user"]


async def test_no_json_mode_sends_no_response_format(monkeypatch):
    seen = []
    llm, _ = _llm(lambda r: seen.append(r) or httpx.Response(200, json=OK), monkeypatch)
    await llm.complete("m", "s", "u", 10, json_mode=False)
    assert "response_format" not in json.loads(seen[0].content)


async def test_rate_limit_fails_fast_without_waiting(monkeypatch):
    calls = []
    llm, sleeps = _llm(
        lambda r: calls.append(r) or httpx.Response(429, headers={"retry-after": "3"}), monkeypatch
    )
    with pytest.raises(LLMBusyError) as raised:
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert (len(calls), sleeps) == (1, [])
    assert raised.value.retry_after_s == 3.0  # passed on for the message, never slept on


async def test_rate_limit_passes_on_a_daily_wait_without_sleeping(monkeypatch):
    llm, sleeps = _llm(lambda r: httpx.Response(429, headers={"retry-after": "7200"}), monkeypatch)
    with pytest.raises(LLMBusyError) as raised:
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert (raised.value.retry_after_s, sleeps) == (7200.0, [])


@pytest.mark.parametrize("header", [None, "soon", "-5", "nan", "inf", "86401", ""])
async def test_rate_limit_with_a_missing_or_bad_wait_gives_none(monkeypatch, header):
    headers = {} if header is None else {"retry-after": header}
    llm, _ = _llm(lambda r: httpx.Response(429, headers=headers), monkeypatch)
    with pytest.raises(LLMBusyError) as raised:
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert raised.value.retry_after_s is None


async def test_server_error_retries_then_succeeds(monkeypatch):
    answers = [httpx.Response(503, headers={"retry-after": "3"}), httpx.Response(200, json=OK)]
    llm, sleeps = _llm(lambda r: answers.pop(0), monkeypatch)
    reply = await llm.complete("m", "s", "u", 10, json_mode=True)
    assert reply.input_tokens == 120
    assert sleeps == [3.0]


async def test_server_errors_until_retries_run_out_is_busy(monkeypatch):
    llm, sleeps = _llm(lambda r: httpx.Response(503), monkeypatch, retries=2)
    with pytest.raises(LLMBusyError):
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert len(sleeps) == 2  # capped retries


async def test_long_retry_after_is_capped(monkeypatch):
    answers = [httpx.Response(502, headers={"retry-after": "3600"}), httpx.Response(200, json=OK)]
    llm, sleeps = _llm(lambda r: answers.pop(0), monkeypatch)
    await llm.complete("m", "s", "u", 10, json_mode=True)
    assert sleeps == [MAX_WAIT_S]


async def test_unreadable_retry_after_uses_backoff(monkeypatch):
    answers = [httpx.Response(500, headers={"retry-after": "soon"}), httpx.Response(200, json=OK)]
    llm, sleeps = _llm(lambda r: answers.pop(0), monkeypatch)
    await llm.complete("m", "s", "u", 10, json_mode=True)
    assert sleeps == [1.0]


async def test_network_error_retries_then_busy(monkeypatch):
    def handler(request):
        raise httpx.ConnectError("refused")

    llm, sleeps = _llm(handler, monkeypatch, retries=1)
    with pytest.raises(LLMBusyError):
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert sleeps == [1.0]


@pytest.mark.parametrize("status", [400, 401, 404])
async def test_other_errors_are_not_retried(monkeypatch, status):
    calls = []
    llm, _ = _llm(lambda r: calls.append(r) or httpx.Response(status), monkeypatch)
    with pytest.raises(LLMError):
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert len(calls) == 1


@pytest.mark.parametrize(
    "body", [{"choices": []}, {"nope": 1}, {"choices": [{"message": {}}]}, "not json"]
)
async def test_malformed_reply_is_an_error(monkeypatch, body):
    def handler(request):
        if isinstance(body, str):
            return httpx.Response(200, text=body)
        return httpx.Response(200, json=body)

    llm, _ = _llm(handler, monkeypatch)
    with pytest.raises(LLMError):
        await llm.complete("m", "s", "u", 10, json_mode=True)


async def test_non_text_content_becomes_empty_text(monkeypatch):
    body = {"choices": [{"message": {"content": None}}], "usage": None}
    llm, _ = _llm(lambda r: httpx.Response(200, json=body), monkeypatch)
    reply = await llm.complete("m", "s", "u", 10, json_mode=True)
    assert (reply.text, reply.input_tokens) == ("", 0)


async def test_close(monkeypatch):
    llm, _ = _llm(lambda r: httpx.Response(200, json=OK), monkeypatch)
    await llm.close()
    assert llm._client.is_closed


def test_real_client_is_https_with_a_time_limit():
    llm = GroqLLM("gsk_test", "https://api.groq.com/openai/v1", 7.0, 2)
    assert str(llm._client.base_url).startswith("https://")
    assert llm._client.timeout.read == 7.0


# --- reasoning effort and refused JSON --------------------------------------------------------


async def test_reasoning_effort_is_sent_only_when_asked(monkeypatch):
    seen = []
    llm, _ = _llm(lambda r: seen.append(r) or httpx.Response(200, json=OK), monkeypatch)
    await llm.complete("m", "s", "u", 10, json_mode=True, reasoning="low")
    await llm.complete("m", "s", "u", 10, json_mode=True)
    assert json.loads(seen[0].content)["reasoning_effort"] == "low"
    assert "reasoning_effort" not in json.loads(seen[1].content)


def _refusal(code, message="Failed to generate JSON. failed_generation: my secret plan"):
    return httpx.Response(400, json={"error": {"code": code, "message": message}})


async def test_json_validate_failed_is_an_output_error_and_not_retried(monkeypatch, caplog):
    calls = []
    llm, _ = _llm(lambda r: calls.append(r) or _refusal("json_validate_failed"), monkeypatch)
    with caplog.at_level("WARNING"), pytest.raises(LLMOutputError):
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert len(calls) == 1
    [record] = [r for r in caplog.records if r.getMessage() == "model refused"]
    assert (record.status, record.code) == (400, "json_validate_failed")
    # The provider's message can quote the model's text, so it is never logged.
    assert "secret" not in caplog.text


@pytest.mark.parametrize("code", ["Bad Code!", 42, None, "x" * 61])
async def test_odd_error_codes_are_logged_as_unknown(monkeypatch, caplog, code):
    llm, _ = _llm(lambda r: _refusal(code), monkeypatch)
    with caplog.at_level("WARNING"), pytest.raises(LLMError) as raised:
        await llm.complete("m", "s", "u", 10, json_mode=True)
    assert not isinstance(raised.value, LLMOutputError)
    [record] = [r for r in caplog.records if r.getMessage() == "model refused"]
    assert record.code == "unknown"
