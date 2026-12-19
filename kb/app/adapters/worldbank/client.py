"""World Bank Indicators API (v2) adapter for the SeriesSource port. No key needed.

Data: World Development Indicators, CC BY 4.0, commercial use allowed with credit (checked
2026-12-18 on datacatalog.worldbank.org). One GET per series asks for the most recent non-empty
value (mrnev=1). The answer is untrusted: its shape is validated and anything else is an error.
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
from app.core.vocab import GLOBAL

BASE = "https://api.worldbank.org/v2/country"
SERIES = re.compile(r"^[A-Z][A-Z0-9_.]{2,40}$")  # e.g. FP.CPI.TOTL.ZG
COUNTRY = re.compile(r"^[A-Z]{2}$")
WORLD = "WLD"


class _Meta(BaseModel):
    lastupdated: dt.date


class _Row(BaseModel):
    date: str
    value: float | None = None


class WorldBankSource(SeriesSource):
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """transport is for tests only (httpx.MockTransport); real calls use the network."""
        self._client = httpx.AsyncClient(timeout=settings.dataset_timeout_s,
                                         follow_redirects=False, transport=transport)

    async def latest(
        self, series: str, geography: str, row: str | None = None,
    ) -> Observation | None:
        if row is not None:
            raise SeriesError("world bank series have no rows")
        # Both parts go into the URL path, so they must match a fixed pattern first (SSRF).
        if not SERIES.match(series):
            raise SeriesError("bad series code")
        if geography != GLOBAL and not COUNTRY.match(geography):
            raise SeriesError("bad country code")
        place = WORLD if geography == GLOBAL else geography
        url = f"{BASE}/{place}/indicator/{series}"
        try:
            response = await send(self._client, "GET", url, params={"format": "json", "mrnev": 1})
            meta, rows = response.json()
            published = _Meta.model_validate(meta).lastupdated
            found = [_Row.model_validate(row) for row in rows or []]
        except HttpError as exc:  # "status 502", "ReadTimeout": no URL or body in it
            raise SeriesError(f"world bank {series}: {exc}") from exc
        except (ValueError, TypeError, ValidationError) as exc:
            raise SeriesError(f"world bank {series}: unexpected answer") from exc
        if not found or found[0].value is None:
            return None
        try:
            return Observation(year=int(found[0].date), value=Decimal(str(found[0].value)),
                               published_on=published)
        except (ValueError, InvalidOperation) as exc:
            raise SeriesError(f"world bank {series}: bad value") from exc

    async def close(self) -> None:
        await self._client.aclose()
