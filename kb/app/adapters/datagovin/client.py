"""data.gov.in (Open Government Data Platform India) adapter for the SeriesSource port.

Data: Government Open Data License - India (GODL): commercial use allowed with credit to the
provider, the source and the dataset's web address, and no suggestion that the government
endorses Disha (checked 2026-12-18 in the GODL gazette notification on data.gov.in).

A series here is a table (resource ID) with one column per year (`_2023`, `_2024`, ...); the
figure's row ("field=value") picks one line. One GET per figure, filtered to that line. The API
key goes in the query string, so httpx request logs are switched off (app/core/logging.py) and
error messages never hold the URL. The answer is untrusted: its shape is validated.
"""

from __future__ import annotations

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
MAX_ROWS = 5  # a filter on one exact line should match one row; more means a bad row choice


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
        params = {"api-key": self._key.get_secret_value(), "format": "json",
                  "limit": MAX_ROWS, f"filters[{field}]": value}
        try:
            response = await send(self._client, "GET", f"{BASE}/{series}", params=params)
            answer = _Answer.model_validate(response.json())
        except HttpError as exc:  # "status 403", "ReadTimeout": no URL or key in it
            raise SeriesError(f"data.gov.in {series}: {exc}") from exc
        except (ValueError, TypeError, ValidationError) as exc:
            raise SeriesError(f"data.gov.in {series}: unexpected answer") from exc

        # The filter may match loosely; keep only the exact line.
        lines = [line for line in answer.records if str(line.get(field, "")).strip() == value]
        if len(lines) != 1:
            raise SeriesError(f"data.gov.in {series}: {len(lines)} rows match {row!r}")
        return _newest(lines[0], answer.updated_date.date())

    async def close(self) -> None:
        await self._client.aclose()


def _newest(line: dict[str, object], published_on: dt.date) -> Observation | None:
    """The value in the latest year column that holds a number ("NA" and blanks are skipped)."""
    for year, cell in sorted(_year_cells(line), reverse=True):
        if isinstance(cell, bool):  # bool is an int in Python; never a figure
            continue
        if isinstance(cell, int | float | str):
            try:
                value = Decimal(str(cell).replace(",", "").strip())
            except InvalidOperation:
                continue  # "NA", "-", "" and so on
            if value.is_finite():
                return Observation(year=year, value=value, published_on=published_on)
    return None


def _year_cells(line: dict[str, object]) -> list[tuple[int, object]]:
    cells = []
    for name, cell in line.items():
        match = YEAR_COLUMN.match(name)
        if match:
            cells.append((int(match.group(1)), cell))
    return cells
