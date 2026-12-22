"""data.gov.in (Open Government Data Platform India) adapter for the SeriesSource port.

Data: Government Open Data License - India (GODL): commercial use allowed with credit to the
provider, the source and the dataset's web address, and no suggestion that the government
endorses Disha (checked 2026-12-18 in the GODL gazette notification on data.gov.in).

A series here is a table (resource ID) with one column per year (`_2023`, `_2024`, ...); the
figure's row ("field=value") picks one line. The whole table is downloaded once per run, so its
lines can be added up and compared with its own Total line (ANSWERS 131): a mistyped number
breaks the sum. The API key goes in the query string, so httpx request logs are switched off
(app/core/logging.py) and error messages never hold the URL. The answer is untrusted: its shape
is validated.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import re
from decimal import Decimal, InvalidOperation

import httpx
from pydantic import BaseModel, ValidationError

from app.adapters.http import HttpError, send
from app.core.config import Settings
from app.core.ports import Observation, SeriesError, SeriesSource

BASE = "https://api.data.gov.in/resource"
RESOURCE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
YEAR_COLUMN = re.compile(r"^_(\d{4})$")  # how data.gov.in names year columns
USER_AGENT = "dataset-loader/1.0"
MAX_ROWS = 500  # a full page means the table may be cut off, so it is refused
TOTAL = "Total"  # the line that holds the sum of all the others


class _Answer(BaseModel):
    updated_date: dt.datetime
    records: list[dict[str, object]]


class DataGovInSource(SeriesSource):
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """transport is for tests only (httpx.MockTransport); real calls use the network."""
        self._key = settings.data_gov_in_api_key
        # data.gov.in never answers httpx's default User-Agent (found 2026-12-18), so send a
        # plain one. It names no person, project or address.
        self._client = httpx.AsyncClient(timeout=settings.dataset_timeout_s,
                                         follow_redirects=False, transport=transport,
                                         headers={"User-Agent": USER_AGENT})
        self._lock = asyncio.Lock()  # figures are fetched at the same time; download once
        self._tables: dict[str, _Answer] = {}

    async def latest(
        self, series: str, geography: str, row: str | None = None,
    ) -> Observation | None:
        if not RESOURCE.match(series):  # goes into the URL path (SSRF)
            raise SeriesError("bad resource ID")
        if geography != "IN":
            raise SeriesError("data.gov.in figures are for India (IN) only")
        if row is None or "=" not in row:
            raise SeriesError("a data.gov.in figure needs a row (field=value)")
        field, value = row.split("=", 1)
        async with self._lock:
            if series not in self._tables:
                self._tables[series] = await self._download(series)
        table = self._tables[series]
        lines = [line for line in table.records if _name(line, field) == value]
        if len(lines) != 1:
            raise SeriesError(f"data.gov.in {series}: {len(lines)} rows match {row!r}")
        found = _newest(lines[0])
        if found is None:
            return None
        year, number = found
        return Observation(year=year, value=number, published_on=table.updated_date.date(),
                           doubt=_doubt(table.records, field, year))

    async def _download(self, series: str) -> _Answer:
        params = {"api-key": self._key.get_secret_value(), "format": "json", "limit": MAX_ROWS}
        try:
            response = await send(self._client, "GET", f"{BASE}/{series}", params=params)
            table = _Answer.model_validate(response.json())
        except HttpError as exc:  # "status 403", "ReadTimeout": no URL or key in it
            raise SeriesError(f"data.gov.in {series}: {exc}") from exc
        except (ValueError, TypeError, ValidationError) as exc:
            raise SeriesError(f"data.gov.in {series}: unexpected answer") from exc
        if len(table.records) >= MAX_ROWS:
            raise SeriesError(f"data.gov.in {series}: more than {MAX_ROWS} rows")
        return table

    async def close(self) -> None:
        await self._client.aclose()


def _name(line: dict[str, object], field: str) -> str:
    return str(line.get(field, "")).strip()


def _number(cell: object) -> Decimal | None:
    """None for "NA", blanks and anything else that is not a number."""
    if isinstance(cell, bool) or not isinstance(cell, int | float | str):
        return None  # bool is an int in Python; never a figure
    try:
        value = Decimal(str(cell).replace(",", "").strip())
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def _newest(line: dict[str, object]) -> tuple[int, Decimal] | None:
    """The latest year that holds a number, and that number."""
    for year, cell in sorted(_year_cells(line), key=lambda pair: pair[0], reverse=True):
        value = _number(cell)
        if value is not None:
            return year, value
    return None


def _doubt(lines: list[dict[str, object]], field: str, year: int) -> str | None:
    """Why that year's numbers can't be trusted yet; None when the lines add up to the total."""
    totals = [_number(line.get(f"_{year}")) for line in lines if _name(line, field) == TOTAL]
    if len(totals) != 1 or totals[0] is None:
        return "the table has no total to check it against"
    others = [_number(line.get(f"_{year}")) for line in lines if _name(line, field) != TOTAL]
    added = sum((n for n in others if n is not None), Decimal(0))
    if added != totals[0]:
        return f"the table does not add up: its lines give {added}, its total says {totals[0]}"
    return None


def _year_cells(line: dict[str, object]) -> list[tuple[int, object]]:
    cells = []
    for name, cell in line.items():
        match = YEAR_COLUMN.match(name)
        if match:
            cells.append((int(match.group(1)), cell))
    return cells
