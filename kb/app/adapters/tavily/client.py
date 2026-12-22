"""Tavily adapter for the WebSearch port. HTTPS, a timeout on every call, one retry at most,
and the response read as untrusted input: bad shapes are dropped, lengths are capped."""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

import httpx
from pydantic import BaseModel, ValidationError

from app.adapters.http import HttpError, send
from app.core.config import Settings
from app.core.ports import WebResult, WebSearch, WebSearchError

URL = "https://api.tavily.com/search"
MAX_CONTENT = 2000
"""Characters kept per hit; the token cap trims further."""


class _Hit(BaseModel):
    url: str
    title: str = ""
    content: str = ""
    published_date: str | None = None


class _Answer(BaseModel):
    results: list[_Hit] = []


class TavilySearch(WebSearch):
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """transport is for tests only (httpx.MockTransport); real calls use the network."""
        self._key = settings.tavily_api_key
        self._client = httpx.AsyncClient(timeout=settings.web_timeout_s, follow_redirects=False,
                                         transport=transport)

    async def search(self, query: str, domains: Sequence[str], max_results: int) -> list[WebResult]:
        body = {
            "query": query,
            "search_depth": "basic",  # 1 credit per search on the free plan
            "max_results": max_results,
            "include_domains": list(domains),
            "include_answer": False,
            "include_raw_content": False,
        }
        headers = {"Authorization": f"Bearer {self._key.get_secret_value()}"}
        response = await self._post(body, headers)
        try:
            answer = _Answer.model_validate(response.json())
        except (ValueError, ValidationError) as exc:
            raise WebSearchError("unexpected response shape") from exc
        return [
            WebResult(url=hit.url, title=hit.title[:300], content=hit.content[:MAX_CONTENT],
                      published=_date(hit.published_date))
            for hit in answer.results[:max_results]
        ]

    async def _post(self, body: dict, headers: dict[str, str]) -> httpx.Response:
        try:
            return await send(self._client, "POST", URL, json=body, headers=headers)
        except HttpError as exc:
            raise WebSearchError(str(exc)) from exc

    async def close(self) -> None:
        await self._client.aclose()


def _date(value: str | None) -> dt.date | None:
    """Tavily dates come in a few formats; only the leading YYYY-MM-DD is trusted."""
    if not value:
        return None
    try:
        return dt.date.fromisoformat(value[:10])
    except ValueError:
        return None
