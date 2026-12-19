"""SEC Form D adapter against a fake HTTP server (httpx.MockTransport) and small made-up ZIP
files: no network, no real email."""

import io
import zipfile
from datetime import date
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr

from app.adapters.secformd import client
from app.adapters.secformd.client import SecFormDSource
from app.core.config import Settings
from app.core.ports import SeriesError

pytestmark = pytest.mark.anyio
SETTINGS = Settings(_env_file=None, app_env="development",
                    sec_contact_email=SecretStr("tester@example.com"))
TODAY = date(2026, 12, 19)  # last finished quarter: 2026 Q3
HEADS = {
    "FORMDSUBMISSION.tsv": ["ACCESSIONNUMBER", "TESTORLIVE"],
    "ISSUERS.tsv": ["ACCESSIONNUMBER", "IS_PRIMARYISSUER_FLAG", "STATEORCOUNTRY"],
    "OFFERING.tsv": ["ACCESSIONNUMBER", "INDUSTRYGROUPTYPE", "ISAMENDMENT",
                     "ISPOOLEDINVESTMENTFUNDTYPE", "TOTALAMOUNTSOLD"],
}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "REQUEST_GAP_S", 0)
    monkeypatch.setattr(client, "MIN_SAMPLE", 3)


def quarter_zip(offerings: list[tuple], folder: str = "2026Q3_d") -> bytes:
    """offerings: (group, amount sold, amendment, fund, state, live)."""
    tables = {name: ["\t".join(head)] for name, head in HEADS.items()}
    for n, (group, sold, amendment, fund, state, live) in enumerate(offerings):
        number = f"0000000000-26-{n:06d}"
        tables["FORMDSUBMISSION.tsv"].append(f"{number}\t{'LIVE' if live else 'TEST'}")
        tables["ISSUERS.tsv"].append(f"{number}\tYES\t{state}")
        tables["OFFERING.tsv"].append(
            f"{number}\t{group}\t{str(amendment).lower()}\t{'true' if fund else ''}\t{sold}")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, lines in tables.items():
            archive.writestr(f"{folder}/{name}", "\n".join(lines) + "\n")
    return buffer.getvalue()


def ok(group: str, sold: object) -> tuple:
    return (group, sold, False, False, "CA", True)


GOOD = quarter_zip([ok("Other Technology", 100), ok("Other Technology", 300),
                    ok("Other Technology", 200), ok("Restaurants", 50)])


def server(files: dict[str, bytes], seen: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        name = request.url.path.rsplit("/", 1)[-1]
        if name in files and "datastandardsinnovation" in request.url.path:
            return httpx.Response(200, content=files[name],
                                  headers={"last-modified": "Wed, 07 Oct 2026 15:44:59 GMT"})
        return httpx.Response(404)
    return httpx.MockTransport(handler)


def year_of(data: bytes = GOOD) -> dict[str, bytes]:
    return {name: data for name in ("2026q3_d.zip", "2026q2_d.zip", "2026q1_d.zip",
                                    "2025q4_d.zip")}


def source(files: dict[str, bytes], seen: list | None = None) -> SecFormDSource:
    return SecFormDSource(SETTINGS, transport=server(files, seen), today=TODAY)


async def test_median_of_the_last_four_quarters_downloaded_once() -> None:
    seen: list = []
    sec = source(year_of(), seen)
    tech = await sec.latest("Other Technology", "US")
    everyone = await sec.latest("operating-companies", "US")
    assert tech is not None and everyone is not None
    assert (tech.year, tech.value, tech.published_on) == (2026, Decimal(200), date(2026, 10, 7))
    assert everyone.value == Decimal(150)  # 100, 300, 200, 50 four times: median 150
    assert len(seen) == 4  # one download per quarter, shared by every figure
    assert all(r.headers["user-agent"] == "DishaAdvisory tester@example.com" for r in seen)
    assert all(r.url.host == "www.sec.gov" for r in seen)


async def test_amendments_funds_foreign_test_and_zero_offerings_do_not_count() -> None:
    noise = [("Other Technology", 9_000, True, False, "CA", True),   # amendment
             ("Other Technology", 9_000, False, True, "CA", True),   # fund
             ("Other Technology", 9_000, False, False, "K3", True),  # foreign issuer
             ("Other Technology", 9_000, False, False, "CA", False),  # test filing
             ok("Other Technology", 0), ok("Other Technology", "NA")]
    data = quarter_zip([ok("Other Technology", 100), *noise])
    result = await source(year_of(data)).latest("Other Technology", "US")
    assert result is not None and result.value == Decimal(100)


async def test_too_few_offerings_means_no_value() -> None:
    data = quarter_zip([ok("Agriculture", 10)])  # MIN_SAMPLE is 3 here; a year gives 4
    files = {"2026q3_d.zip": data, "2026q2_d.zip": quarter_zip([]),
             "2026q1_d.zip": quarter_zip([]), "2025q4_d.zip": quarter_zip([])}
    assert await source(files).latest("Agriculture", "US") is None


async def test_an_unpublished_newest_quarter_is_skipped() -> None:
    files = {name: GOOD for name in ("2026q2_d.zip", "2026q1_d.zip", "2025q4_d.zip",
                                     "2025q3_d.zip")}
    result = await source(files).latest("Other Technology", "US")
    assert result is not None and result.year == 2026


async def test_a_missing_quarter_in_the_middle_stops_the_load() -> None:
    files = year_of()
    del files["2026q1_d.zip"]
    with pytest.raises(SeriesError, match="2026q1"):
        await source(files).latest("Other Technology", "US")


@pytest.mark.parametrize(("series", "geography", "row"), [
    ("Other Technology", "IN", None),       # US only
    ("Other Technology", "US", "a=b"),      # no rows
    ("../../evil", "US", None),             # not a Form D group
    ("https://evil.example", "US", None),
])
async def test_bad_figures_are_refused_before_any_call(series, geography, row) -> None:
    seen: list = []
    with pytest.raises(SeriesError):
        await source(year_of(), seen).latest(series, geography, row)
    assert seen == []


def test_a_missing_or_bad_email_is_refused() -> None:
    for email in ("", "not-an-email", "a@b"):
        with pytest.raises(SeriesError, match="SEC_CONTACT_EMAIL"):
            SecFormDSource(Settings(_env_file=None, app_env="development",
                                    sec_contact_email=SecretStr(email)))


async def test_oversized_files_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "MAX_ZIP_BYTES", 100)
    with pytest.raises(SeriesError, match="too large"):
        await source(year_of()).latest("Other Technology", "US")


async def test_a_table_too_large_once_unpacked_is_refused(
        monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "MAX_TABLE_BYTES", 10)  # guards against ZIP bombs
    with pytest.raises(SeriesError, match="unexpected file"):
        await source(year_of()).latest("Other Technology", "US")


async def test_errors_never_hold_the_email_or_address() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500)
    sec = SecFormDSource(SETTINGS, transport=httpx.MockTransport(handler), today=TODAY)
    with pytest.raises(SeriesError, match="status 500") as caught:
        await sec.latest("Other Technology", "US")
    assert "tester@example.com" not in str(caught.value)
    assert "sec.gov" not in str(caught.value)


def test_a_file_that_is_not_a_zip_is_an_error() -> None:
    with pytest.raises(SeriesError, match="unexpected file"):
        client._amounts_by_group([b"not a zip"])


def test_quarter_end_is_used_when_sec_gives_no_date() -> None:
    assert client._published_on(httpx.Headers(), (2026, 4)) == date(2026, 12, 31)
    assert client._published_on(httpx.Headers(), (2026, 1)) == date(2026, 3, 31)
