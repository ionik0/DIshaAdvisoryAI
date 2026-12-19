"""SEC Form D data sets adapter for the SeriesSource port: typical amount raised in new US
private offerings, by Form D industry group.

Data: sec.gov says its information "may be copied or further distributed" without permission;
cite the SEC; never use its seal or logos (sec.gov/privacy, checked 2026-12-19).
Fair access: at most 10 requests a second, and a User-Agent naming the requester and a contact
email (sec.gov/os/accessing-edgar-data). One run makes at most 8 requests, one after another,
spaced by REQUEST_GAP_S.

The data sets are quarterly ZIP files of tab-separated tables. The last FOUR published quarters
are downloaded once per run (about 15 MB) and kept in memory; every figure then reads from them.
Only new notices (not amendments) count, from live filings whose main issuer is in a US state,
that are not investment funds and that report an amount sold above 0. A group with fewer than
MIN_SAMPLE offerings has no value. All values are untrusted: sizes are capped before anything
is unpacked, and rows that do not parse are skipped.
"""

from __future__ import annotations

import asyncio
import csv
import datetime as dt
import io
import re
import statistics
import zipfile
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from email.utils import parsedate_to_datetime

import httpx

from app.core.config import Settings
from app.core.ports import Observation, SeriesError, SeriesSource

BASES = (  # newer quarters are under the first path, older ones under the second
    "https://www.sec.gov/files/datastandardsinnovation/data/form-d-data-sets",
    "https://www.sec.gov/files/structureddata/data/form-d-data-sets",
)
QUARTERS = 4  # one year of filings: enough offerings per industry, and no seasonal skew
MIN_SAMPLE = 30  # fewer offerings than this is too few for a typical value
REQUEST_GAP_S = 0.2  # 5 requests a second at most, under SEC's limit of 10
MAX_ZIP_BYTES = 30_000_000  # a quarter is about 3.6 MB
MAX_TABLE_BYTES = 60_000_000  # the largest table read (OFFERING) is about 4.5 MB
EMAIL = re.compile(r"^[^@\s]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,}$")

OPERATING = "operating-companies"
"""Every group below except funds, investing, real estate and "Other": the US-wide figure."""
NOT_OPERATING = frozenset({
    "Pooled Investment Fund", "Investing", "REITS and Finance", "Commercial", "Residential",
    "Construction", "Other Real Estate", "Other",
})
GROUPS = frozenset({  # Form D industry groups, as in the data (checked on the 2026 Q3 file)
    "Agriculture", "Commercial Banking", "Insurance", "Investing", "Investment Banking",
    "Pooled Investment Fund", "Other Banking and Financial Services", "Business Services",
    "Coal Mining", "Electric Utilities", "Energy Conservation", "Environmental Services",
    "Oil and Gas", "Other Energy", "Biotechnology", "Health Insurance",
    "Hospitals and Physicians", "Pharmaceuticals", "Other Health Care", "Manufacturing",
    "Commercial", "Construction", "REITS and Finance", "Residential", "Other Real Estate",
    "Retailing", "Restaurants", "Computers", "Telecommunications", "Other Technology",
    "Airlines and Airports", "Lodging and Conventions", "Tourism and Travel Services",
    "Other Travel", "Other",
})
US_STATES = frozenset([  # the 50 states and DC; other codes in the data are foreign countries
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "DC", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS", "MO",
    "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR", "PA",
    "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY",
])


class SecFormDSource(SeriesSource):
    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
        today: dt.date | None = None,
    ) -> None:
        """transport and today are for tests only; real calls use the network and the date."""
        email = settings.sec_contact_email.get_secret_value()
        if not EMAIL.match(email):
            raise SeriesError("SEC_CONTACT_EMAIL is not an email address")
        self._client = httpx.AsyncClient(
            timeout=settings.dataset_timeout_s, follow_redirects=False, transport=transport,
            headers={"User-Agent": f"DishaAdvisory {email}"})
        self._today = today
        self._lock = asyncio.Lock()  # figures are fetched at the same time; download once
        self._values: dict[str, tuple[Decimal, int]] | None = None
        self._year = 0
        self._published = dt.date.min

    async def latest(
        self, series: str, geography: str, row: str | None = None,
    ) -> Observation | None:
        if geography != "US":
            raise SeriesError("SEC Form D figures are for the US only")
        if row is not None:
            raise SeriesError("SEC Form D series have no rows")
        if series != OPERATING and series not in GROUPS:
            raise SeriesError("unknown Form D industry group")
        async with self._lock:
            if self._values is None:
                await self._load()
        found = self._values.get(series) if self._values is not None else None
        if found is None:
            return None
        return Observation(year=self._year, value=found[0], published_on=self._published)

    async def close(self) -> None:
        await self._client.aclose()

    async def _load(self) -> None:
        """Download the newest QUARTERS files, then work out the typical value per group."""
        quarter = _last_finished_quarter(self._today or dt.date.today())
        files: list[bytes] = []
        newest: tuple[int, dt.date] | None = None
        for _ in range(QUARTERS + 1):  # +1: the newest quarter may not be published yet
            found = await self._download(quarter)
            if found is not None:
                data, published = found
                files.append(data)
                if newest is None:
                    newest = (quarter[0], published)
            elif files:  # a gap after the newest file means a missing quarter
                raise SeriesError(f"SEC Form D {quarter[0]}q{quarter[1]}: not found")
            if len(files) == QUARTERS:
                break
            quarter = _previous(quarter)
        if newest is None or len(files) < QUARTERS:
            raise SeriesError("SEC Form D: the last four quarters were not found")
        amounts = await asyncio.to_thread(_amounts_by_group, files)  # CPU work off the loop
        self._values = _typical(amounts)
        self._year, self._published = newest

    async def _download(self, quarter: tuple[int, int]) -> tuple[bytes, dt.date] | None:
        """One quarter's ZIP, or None when it is not published (404 under both paths)."""
        name = f"{quarter[0]}q{quarter[1]}_d.zip"
        for base in BASES:
            await asyncio.sleep(REQUEST_GAP_S)
            try:
                async with self._client.stream("GET", f"{base}/{name}") as response:
                    if response.status_code == 404:
                        continue
                    if response.status_code != 200:
                        raise SeriesError(f"SEC Form D {name}: status {response.status_code}")
                    declared = int(response.headers.get("content-length") or 0)
                    if declared > MAX_ZIP_BYTES:
                        raise SeriesError(f"SEC Form D {name}: file too large")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_ZIP_BYTES:
                            raise SeriesError(f"SEC Form D {name}: file too large")
                    return bytes(body), _published_on(response.headers, quarter)
            except httpx.HTTPError as exc:  # no URL or email in the message
                raise SeriesError(f"SEC Form D {name}: {exc.__class__.__name__}") from exc
        return None


def _last_finished_quarter(today: dt.date) -> tuple[int, int]:
    quarter = (today.month - 1) // 3 + 1
    return _previous((today.year, quarter))


def _previous(quarter: tuple[int, int]) -> tuple[int, int]:
    year, number = quarter
    return (year - 1, 4) if number == 1 else (year, number - 1)


def _published_on(headers: httpx.Headers, quarter: tuple[int, int]) -> dt.date:
    """When SEC posted the file (Last-Modified); if missing, the quarter's last day."""
    try:
        return parsedate_to_datetime(headers["last-modified"]).date()
    except (KeyError, TypeError, ValueError):
        year, number = quarter
        next_quarter_start = dt.date(year + (number == 4), number * 3 % 12 + 1, 1)
        return next_quarter_start - dt.timedelta(days=1)


def _amounts_by_group(files: list[bytes]) -> dict[str, list[Decimal]]:
    amounts: dict[str, list[Decimal]] = defaultdict(list)
    for data in files:
        try:
            archive = zipfile.ZipFile(io.BytesIO(data))
            live = {r["ACCESSIONNUMBER"] for r in _table(archive, "FORMDSUBMISSION.tsv")
                    if r.get("TESTORLIVE") == "LIVE"}
            in_us = {r["ACCESSIONNUMBER"] for r in _table(archive, "ISSUERS.tsv")
                     if r.get("IS_PRIMARYISSUER_FLAG") == "YES"
                     and r.get("STATEORCOUNTRY") in US_STATES}
            for r in _table(archive, "OFFERING.tsv"):
                group = r.get("INDUSTRYGROUPTYPE")
                if (group not in GROUPS or r.get("ISAMENDMENT") != "false"
                        or r.get("ISPOOLEDINVESTMENTFUNDTYPE") == "true"
                        or r["ACCESSIONNUMBER"] not in live
                        or r["ACCESSIONNUMBER"] not in in_us):
                    continue
                try:
                    sold = Decimal(r.get("TOTALAMOUNTSOLD") or "")
                except InvalidOperation:
                    continue
                if sold.is_finite() and sold > 0:
                    amounts[group].append(sold)
        except (zipfile.BadZipFile, KeyError, UnicodeDecodeError, csv.Error) as exc:
            raise SeriesError(f"SEC Form D: unexpected file ({exc.__class__.__name__})") from exc
    return amounts


def _table(archive: zipfile.ZipFile, name: str) -> csv.DictReader:
    matches = [info for info in archive.infolist() if info.filename.endswith("/" + name)]
    if len(matches) != 1 or matches[0].file_size > MAX_TABLE_BYTES:
        raise KeyError(name)  # missing, doubled or too large once unpacked
    text = io.TextIOWrapper(archive.open(matches[0]), encoding="utf-8", errors="replace")
    return csv.DictReader(text, delimiter="\t")


def _typical(amounts: dict[str, list[Decimal]]) -> dict[str, tuple[Decimal, int]]:
    """Median amount sold per group and for all operating companies; small groups dropped."""
    everything = [a for group, values in amounts.items() if group not in NOT_OPERATING
                  for a in values]
    result = {}
    for group, values in [*amounts.items(), (OPERATING, everything)]:
        if len(values) >= MIN_SAMPLE:
            result[group] = (statistics.median(values), len(values))
    return result
