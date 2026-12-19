"""World Bank adapter against a fake HTTP server (httpx.MockTransport): no network."""

from datetime import date
from decimal import Decimal

import httpx
import pytest

from app.adapters.worldbank.client import WorldBankSource
from app.core.config import Settings
from app.core.ports import SeriesError

pytestmark = pytest.mark.anyio
SETTINGS = Settings(_env_file=None, app_env="development")
META = {"page": 1, "pages": 1, "per_page": 50, "total": 1, "lastupdated": "2026-12-16"}


def answer(value: object = 2.39884954182294, year: str = "2025") -> list:
    return [META, [{"indicator": {"id": "FP.CPI.TOTL.ZG"}, "date": year, "value": value}]]


def source(handler) -> WorldBankSource:
    return WorldBankSource(SETTINGS, transport=httpx.MockTransport(handler))


async def test_asks_for_the_latest_value_and_reads_it() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        return httpx.Response(200, json=answer())

    result = await source(handler).latest("FP.CPI.TOTL.ZG", "IN")
    assert seen[0].path == "/v2/country/IN/indicator/FP.CPI.TOTL.ZG"
    assert seen[0].params["mrnev"] == "1" and seen[0].params["format"] == "json"
    assert result is not None
    assert (result.year, result.value, result.published_on) == (
        2025, Decimal("2.39884954182294"), date(2026, 12, 16))


async def test_global_means_the_world_aggregate() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(200, json=answer())

    await source(handler).latest("NY.GDP.MKTP.KD.ZG", "GLOBAL")
    assert seen == ["/v2/country/WLD/indicator/NY.GDP.MKTP.KD.ZG"]


@pytest.mark.parametrize("body", [[META, None], [META, []], answer(value=None)])
async def test_no_value_gives_none(body: list) -> None:
    fake = source(lambda request: httpx.Response(200, json=body))
    assert await fake.latest("SP.POP.TOTL", "IN") is None


@pytest.mark.parametrize(("series", "geography"), [
    ("../admin", "IN"), ("SP.POP.TOTL?x=1", "IN"), ("SP.POP.TOTL", "IND"), ("SP.POP.TOTL", "in"),
])
async def test_codes_are_checked_before_any_call(series: str, geography: str) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json=answer())

    with pytest.raises(SeriesError):
        await source(handler).latest(series, geography)
    assert calls == []


@pytest.mark.parametrize("response", [
    httpx.Response(200, text="not json"),
    httpx.Response(200, json=[{"message": [{"id": "120", "value": "Invalid value"}]}]),
    httpx.Response(200, json=answer(year="latest")),
    httpx.Response(302, headers={"Location": "https://example.com"}),
    httpx.Response(404, json={}),
    httpx.Response(503, json={}),
])
async def test_bad_answers_raise_a_series_error(response: httpx.Response) -> None:
    with pytest.raises(SeriesError):
        await source(lambda request: response).latest("SP.POP.TOTL", "IN")


async def test_a_server_error_is_retried_once() -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(500) if len(calls) == 1 else httpx.Response(200, json=answer())

    assert await source(handler).latest("SP.POP.TOTL", "IN") is not None
    assert len(calls) == 2


async def test_the_error_names_the_status_but_not_the_address() -> None:
    with pytest.raises(SeriesError, match="status 502") as caught:
        await source(lambda request: httpx.Response(502)).latest("SP.POP.TOTL", "IN")
    assert "worldbank.org" not in str(caught.value)


async def test_a_row_is_refused() -> None:
    with pytest.raises(SeriesError, match="no rows"):
        await source(lambda request: httpx.Response(200, json=answer())).latest(
            "SP.POP.TOTL", "IN", "industry_=AI")
