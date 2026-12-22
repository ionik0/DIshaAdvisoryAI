"""Dataset loaders: figure list checks (K1), all-or-nothing fetch (K12), expiry (K8), fakes only."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.adapters.fake.series import FakeSeriesSource
from app.core.ports import Observation
from app.core.vocab import Refresh, TagType
from app.features.datasets import service
from app.features.datasets.models import Figure
from app.features.ingestion.models import Source

pytestmark = pytest.mark.anyio
TODAY = date(2026, 12, 18)
REGISTER = {
    "world-bank": Source(
        id="world-bank", name="World Bank", url="https://data.worldbank.org",
        licence="CC BY 4.0", terms_checked_on=TODAY, reviewer="developer",
        tag_type=TagType.MARKET_DATA, refresh=Refresh.QUARTERLY,
    )
}


def figure(**changes: object) -> Figure:
    values = {"source": "world-bank", "series": "FP.CPI.TOTL.ZG", "metric": "inflation",
              "unit": "percent", "industry": "all", "geography": "IN", "low": -100, "high": 100}
    return Figure(**{**values, **changes})


def seen(year: int = 2025, value: str = "2.39884954182294") -> Observation:
    return Observation(year=year, value=Decimal(value), published_on=date(2026, 12, 16))


async def test_figures_become_dated_benchmarks_that_expire() -> None:
    fake = FakeSeriesSource({("FP.CPI.TOTL.ZG", "IN"): seen()})
    collected = await service.collect([figure()], {"world-bank": fake}, REGISTER, TODAY)
    [b] = collected.benchmarks
    assert b.benchmark_id == "bm_world-bank_2025_in_all_inflation"
    assert b.value == Decimal("2.3988")  # 4 decimal places, as stored
    assert b.published_on == date(2026, 12, 16)
    assert b.valid_until == TODAY + timedelta(days=120)  # quarterly source


async def test_missing_and_stale_values_are_skipped_and_reported() -> None:
    fake = FakeSeriesSource({("A.B.C", "IN"): None, ("D.E.F", "IN"): seen(year=2019)})
    figures = [figure(series="A.B.C", metric="aa"), figure(series="D.E.F", metric="dd")]
    collected = await service.collect(figures, {"world-bank": fake}, REGISTER, TODAY)
    assert collected.benchmarks == []
    assert [reason for _, reason in collected.skipped] == [
        "the source has no value", "value is from 2019"]


async def test_one_failed_fetch_stops_the_whole_load_and_names_every_failure() -> None:
    fake = FakeSeriesSource({("A.B.C", "IN"): seen()}, failing=frozenset({"X.Y", "Z.W"}))
    figures = [figure(series="A.B.C", metric="aa"), figure(series="X.Y", metric="xx"),
               figure(series="Z.W", metric="zz")]
    with pytest.raises(service.DatasetError, match="X.Y.*Z.W"):
        await service.collect(figures, {"world-bank": fake}, REGISTER, TODAY)


async def test_unregistered_source_is_refused_before_any_fetch() -> None:
    fake = FakeSeriesSource()
    with pytest.raises(service.DatasetError, match="source register"):
        await service.collect([figure(source="blog")], {"blog": fake}, REGISTER, TODAY)
    assert fake.calls == []


async def test_a_source_without_a_loader_is_refused() -> None:
    with pytest.raises(service.DatasetError, match="No loader"):
        await service.collect([figure()], {}, REGISTER, TODAY)


@pytest.mark.parametrize("changes", [{"unit": "lakh"}, {"geography": "India"}])
def test_bad_figures_are_refused_offline(changes: dict) -> None:
    with pytest.raises(service.DatasetError):
        service.check_figures([figure(**changes)], REGISTER, TODAY)


def test_two_figures_with_one_id_are_refused() -> None:
    twins = [figure(), figure(series="OTHER.CODE")]  # same metric, industry and country
    with pytest.raises(service.DatasetError, match="same benchmark ID"):
        service.check_figures(twins, REGISTER, TODAY)


def test_duplicate_entries_in_the_list_are_refused(tmp_path: Path) -> None:
    entry = ('[[figure]]\nsource = "world-bank"\nseries = "A.B"\nmetric = "aa"\nunit = "percent"\n'
             'industry = "all"\ngeography = "IN"\nlow = 0\nhigh = 9\n')
    path = tmp_path / "datasets.toml"
    path.write_text(entry + "\n" + entry, encoding="utf-8")
    with pytest.raises(service.DatasetError, match="twice"):
        service.read_figures(path)


async def test_a_preview_shows_what_worked_and_lists_the_failures() -> None:
    fake = FakeSeriesSource({("A.B.C", "IN"): seen()}, failing=frozenset({"X.Y"}))
    figures = [figure(series="A.B.C", metric="aa"), figure(series="X.Y", metric="xx")]
    collected = await service.collect(figures, {"world-bank": fake}, REGISTER, TODAY,
                                      preview=True)
    assert [b.metric for b in collected.benchmarks] == ["aa"]
    assert len(collected.failed) == 1 and "X.Y" in collected.failed[0]


async def test_a_row_reaches_the_source_and_two_rows_of_one_table_are_two_figures() -> None:
    table = "4e0ea34b-b0cd-41d9-a616-b789dd26541b"
    fake = FakeSeriesSource({(table, "IN", "industry_=AI"): seen(2024, "922"),
                             (table, "IN", "industry_=Education"): seen(2024, "1649")})
    figures = [figure(series=table, metric="startups", unit="count", row="industry_=AI",
                      industry="saas-software"),
               figure(series=table, metric="startups", unit="count", row="industry_=Education",
                      industry="edtech")]
    collected = await service.collect(figures, {"world-bank": fake}, REGISTER, TODAY)
    assert sorted(b.value for b in collected.benchmarks) == [Decimal("922"), Decimal("1649")]
    assert (table, "IN", "industry_=AI") in fake.calls


def test_a_row_must_be_field_equals_exact_text() -> None:
    for bad in ("industry_", "Industry=AI", "industry_=AI; DROP", "industry_=" + "x" * 101):
        with pytest.raises(ValidationError):
            figure(row=bad)


def test_a_yearly_figure_stays_live_for_400_days() -> None:
    assert service.VALID_DAYS[Refresh.YEARLY] == 400


@pytest.mark.parametrize("new, size", [
    ("120", "small"), ("80", "small"), ("121", "big"), ("300", "big"), ("34", "big"),
    ("301", "extreme"), ("33", "extreme"), ("1000", "extreme"), ("0", "extreme"),
    ("-100", "extreme"),
])
def test_how_far_counts_and_amounts_may_move(new: str, size: str) -> None:
    assert service.change_size("count", Decimal(100), "count", Decimal(new)) == size


async def test_a_figure_the_source_dropped_is_noticed() -> None:
    from app.adapters.fake.database import FakeDatabase

    fake = FakeSeriesSource({("FP.CPI.TOTL.ZG", "IN"): None})
    collected = await service.collect([figure()], {"world-bank": fake}, REGISTER, TODAY)
    db = FakeDatabase()
    db.answers.append([{"industry": "all", "geography": "IN", "metric": "inflation",
                        "value": "5", "unit": "percent", "year": 2024,
                        "status": "approved"}])
    result = await service.review(db, "world-bank", [figure()], collected, TODAY)
    assert result.lost == ["inflation, all, IN: the source has no value"]
    assert result.same == result.week == result.waiting == []


async def test_a_value_outside_its_normal_range_needs_a_person() -> None:
    fake = FakeSeriesSource({("FP.CPI.TOTL.ZG", "IN"): seen(value="20")})
    collected = await service.collect([figure()], {"world-bank": fake}, REGISTER, TODAY)
    [new] = collected.benchmarks
    old = {"value": "5", "unit": "percent", "year": 2024}
    assert service.compare(old, new, figure(low=0, high=20))[0] == "big"
    size, words = service.compare(old, new, figure(low=0, high=17))
    assert size == "person" and "outside its normal range 0 to 17" in words
    # a value a person already approved is not asked about again
    assert service.compare({**old, "value": "20", "year": 2025}, new, figure(low=0, high=17))[
        0] == "same"


def test_a_range_must_be_a_range() -> None:
    with pytest.raises(ValidationError, match="low must be below high"):
        figure(low=5, high=5)
