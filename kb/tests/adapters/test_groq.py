"""Groq adapter against a fake HTTP server (httpx.MockTransport): no network, no real key."""

import json

import httpx
import pytest

from app.adapters.groq.client import MAX_TEXT, MODEL, GroqAnswerModel
from app.core.config import Settings
from app.core.ports import AnswerModelError

pytestmark = pytest.mark.anyio
SETTINGS = Settings(_env_file=None, app_env="development", groq_api_key="gsk-test")


def client(handler) -> GroqAnswerModel:
    return GroqAnswerModel(SETTINGS, transport=httpx.MockTransport(handler))


def reply(text, usage=None) -> httpx.Response:
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}],
                                     "usage": usage or {"prompt_tokens": 900,
                                                        "completion_tokens": 120}})


async def test_sends_the_key_as_a_header_and_reads_text_and_tokens() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return reply("An answer.")

    result = await client(handler).answer("system", "user", 800)
    assert seen["url"].startswith("https://api.groq.com/")
    assert seen["auth"] == "Bearer gsk-test"
    assert seen["body"]["model"] == MODEL == "openai/gpt-oss-20b"
    assert seen["body"]["max_completion_tokens"] == 800
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert "gsk-test" not in json.dumps(seen["body"])
    assert (result.text, result.input_tokens, result.output_tokens) == ("An answer.", 900, 120)


async def test_a_long_reply_is_cut() -> None:
    result = await client(lambda request: reply("x" * 9000)).answer("s", "u", 800)
    assert len(result.text) == MAX_TEXT


@pytest.mark.parametrize("response", [
    httpx.Response(200, text="not json"),
    httpx.Response(200, json={"choices": []}),
    httpx.Response(200, json={"choices": [{"no": "message"}]}),
    httpx.Response(401, json={}),
    httpx.Response(500, json={}),
])
async def test_bad_answers_raise(response: httpx.Response) -> None:
    with pytest.raises(AnswerModelError):
        await client(lambda request: response).answer("s", "u", 800)


async def test_429_is_not_retried() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, json={})

    with pytest.raises(AnswerModelError, match="429"):
        await client(handler).answer("s", "u", 800)
    assert len(calls) == 1


async def test_a_5xx_is_retried_once() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(503, json={}) if len(calls) == 1 else reply("ok")

    assert (await client(handler).answer("s", "u", 800)).text == "ok"
    assert len(calls) == 2
