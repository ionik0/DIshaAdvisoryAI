"""Dataset loaders: fetch the latest value of every figure in the list from its official source
and turn it into benchmarks for the ingestion review queue (K1, K2, K12).

Fetching is separate from saving, so `preview` works without a database. One failed series
stops the whole load (all-or-nothing); a series with no recent value is skipped and reported.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

from pydantic import ValidationError

from app.core.ports import Observation, SeriesError, SeriesSource
from app.core.vocab import Refresh
from app.features.datasets.models import Figure
from app.features.ingestion.service import Benchmark, Source  # ingestion's public types

MAX_AGE_YEARS = 5
"""A value older than this is too stale to quote; it is skipped and reported."""
VALID_DAYS = {Refresh.WEEKLY: 14, Refresh.MONTHLY: 45, Refresh.QUARTERLY: 120,
              Refresh.YEARLY: 400}
"""How long a fetched figure stays live: one refresh cycle plus slack; then it expires (K8)."""
CONCURRENT_CALLS = 4  # polite to free public APIs
FOUR_PLACES = Decimal("0.0001")  # kb_benchmarks keeps 4 decimal places


class DatasetError(ValueError):
    """The figure list or a fetch is wrong. Nothing is saved."""


@dataclass(frozen=True)
class Collected:
    benchmarks: list[Benchmark]
    skipped: list[tuple[Figure, str]]  # figure and the reason, for the reviewer
    failed: list[str]  # fetches that failed; only a preview gets here with any


def read_figures(path: Path) -> list[Figure]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    try:
        figures = [Figure(**entry) for entry in data.get("figure", [])]
    except ValidationError as exc:
        raise DatasetError(f"{path.name}: {exc}") from exc
    keys = [figure.key for figure in figures]
    if len(keys) != len(set(keys)):
        raise DatasetError(f"{path.name}: the same source, series, country and row appear twice.")
    return figures


def check_figures(
    figures: Sequence[Figure], register: Mapping[str, Source], today: dt.date,
) -> None:
    """Every figure's source is registered (K1) and its fields make a valid benchmark (unit,
    country, ID). Runs offline, before anything is fetched."""
    unknown = sorted({f.source for f in figures} - register.keys())
    if unknown:
        raise DatasetError(f"Not in the source register: {unknown}")
    sample = Observation(year=today.year, value=Decimal(0), published_on=today)
    ids = [_benchmark(f, sample, register[f.source], today).benchmark_id for f in figures]
    if len(ids) != len(set(ids)):
        raise DatasetError("Two figures would get the same benchmark ID (same metric and place).")


async def collect(
    figures: Sequence[Figure], sources: Mapping[str, SeriesSource],
    register: Mapping[str, Source], today: dt.date, preview: bool = False,
) -> Collected:
    """preview=True keeps going past failed fetches so the reviewer sees everything; a load
    (preview=False) stops if any fetch failed, so nothing partial is saved."""
    check_figures(figures, register, today)
    missing = sorted({f.source for f in figures} - sources.keys())
    if missing:
        raise DatasetError(f"No loader set up for: {missing}")
    gate = asyncio.Semaphore(CONCURRENT_CALLS)

    async def fetch(figure: Figure) -> Observation | None:
        async with gate:
            return await sources[figure.source].latest(figure.series, figure.geography,
                                                       figure.row)

    results = await asyncio.gather(*(fetch(f) for f in figures), return_exceptions=True)
    pairs = list(zip(figures, results, strict=True))
    failed = [f"{figure_name(f)}: {r}" for f, r in pairs
              if isinstance(r, SeriesError)]
    if failed and not preview:
        raise DatasetError("Fetch failed, nothing saved: " + "; ".join(failed))
    for result in results:
        if isinstance(result, BaseException) and not isinstance(result, SeriesError):
            # a bug, not a provider problem: stop loudly
            raise result

    benchmarks, skipped = [], []
    for figure, observation in pairs:
        if isinstance(observation, SeriesError):
            continue  # listed in failed
        if observation is None:
            skipped.append((figure, "the source has no value"))
        elif observation.year < today.year - MAX_AGE_YEARS or observation.year > today.year:
            skipped.append((figure, f"value is from {observation.year}"))
        else:
            benchmarks.append(_benchmark(figure, observation, register[figure.source], today))
    return Collected(benchmarks, skipped, failed)


def _benchmark(
    figure: Figure, observation: Observation, source: Source, today: dt.date,
) -> Benchmark:
    days = VALID_DAYS.get(source.refresh)
    try:
        return Benchmark(
            source=figure.source, industry=figure.industry, metric=figure.metric,
            value=observation.value.quantize(FOUR_PLACES, rounding=ROUND_HALF_EVEN),
            unit=figure.unit, year=observation.year, geography=figure.geography,
            indicative=figure.indicative, published_on=observation.published_on,
            valid_until=today + dt.timedelta(days=days) if days else None,
        )
    except ValidationError as exc:
        raise DatasetError(f"{figure_name(figure)}: {exc}") from exc


def figure_name(figure: Figure) -> str:
    """How a figure is named in messages: source/series/country, plus the row if any."""
    name = f"{figure.source}/{figure.series}/{figure.geography}"
    return f"{name} [{figure.row}]" if figure.row else name
