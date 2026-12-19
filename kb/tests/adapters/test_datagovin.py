"""data.gov.in adapter against a fake HTTP server (httpx.MockTransport): no network, no real key."""

from datetime import date
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from app.adapters.datagovin.client import DataGovInSource
from app.core.config import Settings
from app.core.ports import SeriesError

pytestmark = pytest.mark.anyio
SETTINGS = Settings(_env_file=None, app_env="development",
                    data_gov_in_api_key=SecretStr("test-key-not-real"))
TABLE = "4e0ea34b-b0cd-41d9-a616-b789dd26541b"
AI = {"sl__no_": "4", "industry_": "AI", "_2020": 300, "_2023": 514, "_2024": 922}


def answer(*records: dict) -> dict:
    return {"updated_date": "2025-06-27T11:02:45Z", "total": len(records), "records": list(records)}


def source(handler) -> DataGovInSource:
    return DataGovInSource(SETTINGS, transport=httpx.MockTransport(handler))


async def test_asks_for_one_line_and_reads_the_latest_year() -> None:
    seen, seen_agents = [], []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url)
        seen_agents.append(request.headers["user-agent"])
        return httpx.Response(200, json=answer(AI))

    result = await source(handler).latest(TABLE, "IN", "industry_=AI")
    assert seen[0].host == "api.data.gov.in" and seen[0].path == f"/resource/{TABLE}"
    assert seen[0].params["filters[industry_]"] == "AI"
    assert seen[0].params["api-key"] == "test-key-not-real"
    assert seen_agents == ["dataset-loader/1.0"]
    assert result is not None
    assert (result.year, result.value, result.published_on) == (2024, Decimal(922),
                                                                date(2025, 6, 27))


async def test_a_blank_latest_year_falls_back_to_the_year_before() -> None:
    line = {**AI, "_2024": "NA"}
    result = await source(lambda r: httpx.Response(200, json=answer(line))).latest(
        TABLE, "IN", "industry_=AI")
    assert result is not None and (result.year, result.value) == (2023, Decimal(514))


async def test_no_number_in_any_year_means_no_value() -> None:
    line = {"industry_": "AI", "_2023": "NA", "_2024": True}
    assert await source(lambda r: httpx.Response(200, json=answer(line))).latest(
        TABLE, "IN", "industry_=AI") is None


async def test_only_the_exact_line_counts() -> None:
    loose = {**AI, "industry_": "AI and Robotics"}
    with pytest.raises(SeriesError, match="0 rows match"):
        await source(lambda r: httpx.Response(200, json=answer(loose))).latest(
            TABLE, "IN", "industry_=AI")
    with pytest.raises(SeriesError, match="2 rows match"):
        await source(lambda r: httpx.Response(200, json=answer(AI, AI))).latest(
            TABLE, "IN", "industry_=AI")


@pytest.mark.parametrize(("series", "geography", "row"), [
    ("../../evil", "IN", "industry_=AI"),           # not a resource ID: never reaches the URL
    ("https://evil.example/x", "IN", "industry_=AI"),
    (TABLE, "US", "industry_=AI"),                   # India only
    (TABLE, "IN", None),                             # a table needs a row
])
async def test_bad_figures_are_refused_before_any_call(series, geography, row) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no call expected")

    with pytest.raises(SeriesError):
        await source(handler).latest(series, geography, row)


async def test_errors_name_the_status_but_never_the_key_or_address() -> None:
    with pytest.raises(SeriesError, match="status 403") as caught:
        await source(lambda r: httpx.Response(403)).latest(TABLE, "IN", "industry_=AI")
    assert "test-key-not-real" not in str(caught.value)
    assert "api.data.gov.in" not in str(caught.value)


async def test_an_answer_of_the_wrong_shape_is_an_error() -> None:
    with pytest.raises(SeriesError, match="unexpected answer"):
        await source(lambda r: httpx.Response(200, json={"records": "x"})).latest(
            TABLE, "IN", "industry_=AI")
