"""The Bedrock adapter against httpx's built-in mock transport: no network, no key."""

import json

import httpx
import pytest

from app.adapters.bedrock import llm as bedrock_module
from app.adapters.bedrock.llm import BedrockLLM
from app.core.ports import LLMBusyError, LLMError, LLMOutputError
from app.core.retry import MAX_WAIT_S

pytestmark = pytest.mark.anyio

MODEL = "in.anthropic.claude-sonnet-5"
BASE_URL = "https://bedrock-runtime.ap-south-1.amazonaws.com"

OK = {
    "output": {"message": {"role": "assistant", "content": [{"text": '{"summary": "ok"}'}]}},
    "stopReason": "end_turn",
    "usage": {"inputTokens": 120, "outputTokens": 30, "totalTokens": 150},
}


def _llm(handler, monkeypatch, retries=2):
    sleeps = []

    async def no_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(bedrock_module.asyncio, "sleep", no_sleep)
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        base_url=BASE_URL,
        headers={"Authorization": "Bearer bedrock_test"},
    )
    return BedrockLLM("bedrock_test", "ap-south-1", 5, retries, client), sleeps


async def test_complete_sends_one_converse_request(monkeypatch):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=OK)

    llm, _ = _llm(handler, monkeypatch)
    reply = await llm.complete(MODEL, "sys", "question", 1500, json_mode=False)

    assert (reply.text, reply.model) == ('{"summary": "ok"}', MODEL)
    assert (reply.input_tokens, reply.output_tokens) == (120, 30)
    request = seen[0]
    assert request.method == "POST"
    assert request.url.host == "bedrock-runtime.ap-south-1.amazonaws.com"
    assert request.url.scheme == "https"
    assert request.url.path == f"/model/{MODEL}/converse"
    assert request.headers["authorization"] == "Bearer bedrock_test"
    assert json.loads(request.content) == {
        "system": [{"text": "sys"}],
        "messages": [{"role": "user", "content": [{"text": "question"}]}],
        "inferenceConfig": {"maxTokens": 1500, "temperature": 0.2},
    }


async def test_json_mode_adds_the_json_line_to_the_system_text(monkeypatch):
    seen = []
    llm, _ = _llm(lambda r: seen.append(r) or httpx.Response(200, json=OK), monkeypatch)
    await llm.complete(MODEL, "sys", "u", 10, json_mode=True)
    system_text = json.loads(seen[0].content)["system"][0]["text"]
    assert system_text == "sys" + bedrock_module.JSON_ONLY_LINE
    assert system_text.endswith(
        "Answer with one JSON object only, with no text before or after it."
    )


async def test_reasoning_is_accepted_but_not_sent(monkeypatch):
    seen = []
    llm, _ = _llm(lambda r: seen.append(r) or httpx.Response(200, json=OK), monkeypatch)
    await llm.complete(MODEL, "s", "u", 10, json_mode=True, reasoning="low")
    body = json.loads(seen[0].content)
    assert set(body) == {"system", "messages", "inferenceConfig"}


# --- India-only guards -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "model",
    [
        "us.anthropic.claude-sonnet-5",
        "global.anthropic.claude-sonnet-5",
        "anthropic.claude-sonnet-5",
        "eu.anthropic.claude-sonnet-5",
        "in.anthropic/../../x",
        "in.../../x",
        "in.",
        "IN.anthropic.claude-sonnet-5",
        "in.anthropic.claude sonnet",
        "in." + "a" * 200,
        "",
    ],
)
async def test_india_guard_refuses_other_models_before_any_request(monkeypatch, model):
    calls = []
    llm, _ = _llm(lambda r: calls.append(r) or httpx.Response(200, json=OK), monkeypatch)
    with pytest.raises(LLMError) as raised:
        await llm.complete(model, "s", "u", 10, json_mode=True)
    assert not isinstance(raised.value, LLMOutputError)
    assert calls == []


@pytest.mark.parametrize("model", ["in.anthropic.claude-sonnet-5", "in.amazon.nova-pro-v1:0"])
async def test_india_profiles_are_allowed(monkeypatch, model):
    calls = []
    llm, _ = _llm(lambda r: calls.append(r) or httpx.Response(200, json=OK), monkeypatch)
    await llm.complete(model, "s", "u", 10, json_mode=True)
    assert len(calls) == 1


def test_model_id_is_quoted_into_one_path_segment():
    # The guard already refuses "/", but the quoting is a second layer.
    assert bedrock_module.quote("in.amazon.nova-pro-v1:0", safe="") == "in.amazon.nova-pro-v1%3A0"


@pytest.mark.parametrize("region", ["us-east-1", "eu-west-1", "ap-south-3", "", "AP-SOUTH-1"])
def test_region_guard_refuses_regions_outside_india(region):
    with pytest.raises(ValueError):
        BedrockLLM("bedrock_test", region, 5, 2)


@pytest.mark.parametrize("region", ["ap-south-1", "ap-south-2"])
def test_real_client_is_https_india_with_a_time_limit(region):
    llm = BedrockLLM("bedrock_test", region, 7.0, 2)
    assert str(llm._client.base_url) == f"https://bedrock-runtime.{region}.amazonaws.com"
    assert llm._client.timeout.read == 7.0
    assert llm._client.headers["authorization"] == "Bearer bedrock_test"


# --- reading the reply -------------------------------------------------------------------------


async def test_text_of_all_text_blocks_is_joined(monkeypatch):
    body = {
        "output": {
            "message": {
                "content": [
                    {"text": '{"a": '},
                    {"reasoningContent": {"reasoningText": {"text": "hidden"}}},
                    {"text": "1}"},
                    {"text": None},
                ]
            }
        },
        "stopReason": "end_turn",
        "usage": {"inputTokens": 7, "outputTokens": 3},
    }
    llm, _ = _llm(lambda r: httpx.Response(200, json=body), monkeypatch)
    reply = await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ('{"a": 1}', 7, 3)


async def test_missing_usage_counts_as_zero(monkeypatch):
    body = {"output": {"message": {"content": [{"text": "hi"}]}}, "stopReason": "end_turn"}
    llm, _ = _llm(lambda r: httpx.Response(200, json=body), monkeypatch)
    reply = await llm.complete(MODEL, "s", "u", 10, json_mode=False)
    assert (reply.text, reply.input_tokens, reply.output_tokens) == ("hi", 0, 0)


def _cut_off():
    return {
        "output": {"message": {"content": [{"text": '{"summary": "half'}]}},
        "stopReason": "max_tokens",
        "usage": {"inputTokens": 5, "outputTokens": 10},
    }


async def test_cut_off_json_is_an_output_error(monkeypatch):
    llm, _ = _llm(lambda r: httpx.Response(200, json=_cut_off()), monkeypatch)
    with pytest.raises(LLMOutputError):
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)


async def test_cut_off_plain_text_is_returned(monkeypatch):
    llm, _ = _llm(lambda r: httpx.Response(200, json=_cut_off()), monkeypatch)
    reply = await llm.complete(MODEL, "s", "u", 10, json_mode=False)
    assert reply.text == '{"summary": "half'


@pytest.mark.parametrize(
    "body",
    [
        {"nope": 1},
        {"output": {}},
        {"output": {"message": {}}},
        {"output": {"message": {"content": "text"}}},
        {"output": None},
        {"output": {"message": {"content": []}}, "usage": {"inputTokens": "many"}},
        {"output": {"message": {"content": []}}, "usage": [1, 2]},
        [1, 2],
        "not json",
    ],
)
async def test_malformed_reply_is_an_error(monkeypatch, body):
    def handler(request):
        if isinstance(body, str):
            return httpx.Response(200, text=body)
        return httpx.Response(200, json=body)

    llm, _ = _llm(handler, monkeypatch)
    with pytest.raises(LLMError) as raised:
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert str(raised.value) == "unreadable reply"


async def test_log_holds_token_counts_but_no_prompt_or_reply(monkeypatch, caplog):
    llm, _ = _llm(lambda r: httpx.Response(200, json=OK), monkeypatch)
    with caplog.at_level("INFO"):
        await llm.complete(MODEL, "secret system", "secret question", 10, json_mode=True)
    [record] = [r for r in caplog.records if r.getMessage() == "model call"]
    assert (record.model, record.__dict__["in"], record.out) == (MODEL, 120, 30)
    assert "secret" not in caplog.text
    assert "summary" not in caplog.text


# --- errors and retries ------------------------------------------------------------------------


async def test_throttling_fails_fast_without_waiting(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(
            429,
            headers={"retry-after": "3", "x-amzn-ErrorType": "ThrottlingException"},
            json={"message": "Too many requests"},
        )

    llm, sleeps = _llm(handler, monkeypatch)
    with pytest.raises(LLMBusyError):
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert (len(calls), sleeps) == (1, [])


async def test_server_error_retries_then_succeeds(monkeypatch):
    answers = [
        httpx.Response(
            503, headers={"retry-after": "3", "x-amzn-ErrorType": "ServiceUnavailableException"}
        ),
        httpx.Response(200, json=OK),
    ]
    llm, sleeps = _llm(lambda r: answers.pop(0), monkeypatch)
    reply = await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert reply.input_tokens == 120
    assert sleeps == [3.0]


async def test_server_errors_until_retries_run_out_is_busy(monkeypatch):
    calls = []
    llm, sleeps = _llm(lambda r: calls.append(r) or httpx.Response(500), monkeypatch, retries=2)
    with pytest.raises(LLMBusyError):
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert len(calls) == 3
    assert sleeps == [1.0, 2.0]  # capped retries with backoff


async def test_long_retry_after_is_capped(monkeypatch):
    answers = [httpx.Response(502, headers={"retry-after": "3600"}), httpx.Response(200, json=OK)]
    llm, sleeps = _llm(lambda r: answers.pop(0), monkeypatch)
    await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert sleeps == [MAX_WAIT_S]


async def test_network_error_retries_then_busy(monkeypatch):
    calls = []

    def handler(request):
        calls.append(request)
        raise httpx.ConnectError("refused")

    llm, sleeps = _llm(handler, monkeypatch, retries=1)
    with pytest.raises(LLMBusyError) as raised:
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert str(raised.value) == "bedrock unreachable"
    assert (len(calls), sleeps) == (2, [1.0])


async def test_timeout_retries_then_succeeds(monkeypatch):
    answers = []

    def handler(request):
        if not answers:
            answers.append("timed out once")
            raise httpx.ReadTimeout("slow")
        return httpx.Response(200, json=OK)

    llm, sleeps = _llm(handler, monkeypatch)
    reply = await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert (reply.output_tokens, sleeps) == (30, [1.0])


def _refusal(status, error_type):
    return httpx.Response(
        status,
        headers={"x-amzn-ErrorType": error_type},
        json={"message": "Malformed input: my secret plan"},
    )


@pytest.mark.parametrize(
    ("status", "error_type", "logged"),
    [
        (400, "ValidationException", "ValidationException"),
        (403, "AccessDeniedException:http://internal.amazon.com/coral/", "AccessDeniedException"),
        (404, "ResourceNotFoundException", "ResourceNotFoundException"),
    ],
)
async def test_other_errors_are_not_retried_and_the_message_is_not_logged(
    monkeypatch, caplog, status, error_type, logged
):
    calls = []
    llm, sleeps = _llm(lambda r: calls.append(r) or _refusal(status, error_type), monkeypatch)
    with caplog.at_level("WARNING"), pytest.raises(LLMError) as raised:
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert not isinstance(raised.value, LLMOutputError)
    assert str(raised.value) == f"bedrock {status} {logged}"
    assert (len(calls), sleeps) == (1, [])
    [record] = [r for r in caplog.records if r.getMessage() == "model refused"]
    assert (record.status, record.model, record.code) == (status, MODEL, logged)
    # AWS's message can quote the prompt, so it is never logged or put in the error.
    assert "secret" not in caplog.text
    assert "secret" not in str(raised.value)


@pytest.mark.parametrize("error_type", ["Bad Type!", "x" * 61, "", "Throttling-Exception"])
async def test_odd_error_types_are_logged_as_unknown(monkeypatch, caplog, error_type):
    llm, _ = _llm(lambda r: _refusal(400, error_type), monkeypatch)
    with caplog.at_level("WARNING"), pytest.raises(LLMError):
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    [record] = [r for r in caplog.records if r.getMessage() == "model refused"]
    assert record.code == "unknown"


async def test_missing_error_type_header_is_unknown(monkeypatch):
    llm, _ = _llm(lambda r: httpx.Response(400, json={"message": "no"}), monkeypatch)
    with pytest.raises(LLMError) as raised:
        await llm.complete(MODEL, "s", "u", 10, json_mode=True)
    assert str(raised.value) == "bedrock 400 unknown"


async def test_close(monkeypatch):
    llm, _ = _llm(lambda r: httpx.Response(200, json=OK), monkeypatch)
    await llm.close()
    assert llm._client.is_closed
