"""Tavily adapter against a fake HTTP server (httpx.MockTransport): no network, no real key."""

import json

import httpx
import pytest

from app.adapters.tavily.client import MAX_CONTENT, TavilySearch
from app.core.config import Settings
from app.core.ports import WebSearchError

pytestmark = pytest.mark.anyio
SETTINGS = Settings(_env_file=None, app_env="development", tavily_api_key="tvly-test")


def client(handler) -> TavilySearch:
    return TavilySearch(SETTINGS, transport=httpx.MockTransport(handler))


async def test_sends_the_key_as_a_header_and_only_trusted_domains() -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["Authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"results": [
            {"url": "https://inc42.com/a", "title": "T", "content": "x" * 5000,
             "published_date": "2026-12-01T10:00:00Z"}]})

    results = await client(handler).search("q", ["inc42.com"], 5)
    assert seen["auth"] == "Bearer tvly-test"
    assert seen["body"]["include_domains"] == ["inc42.com"]
    assert "tvly-test" not in json.dumps(seen["body"])
    assert len(results[0].content) == MAX_CONTENT
    assert results[0].published.isoformat() == "2026-12-01"


@pytest.mark.parametrize("response", [
    httpx.Response(200, text="not json"),
    httpx.Response(200, json={"results": [{"title": "no url"}]}),
    httpx.Response(401, json={}),
    httpx.Response(503, json={}),
])
async def test_bad_answers_raise_a_web_search_error(response: httpx.Response) -> None:
    with pytest.raises(WebSearchError):
        await client(lambda request: response).search("q", ["inc42.com"], 5)


async def test_a_server_error_is_retried_once() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500) if len(calls) == 1 else httpx.Response(200, json={"results": []})

    assert await client(handler).search("q", ["inc42.com"], 5) == []
    assert len(calls) == 2
