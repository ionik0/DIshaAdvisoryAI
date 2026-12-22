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
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

from pydantic import ValidationError

from app.core.ports import Observation, ReadDatabase, Row, SeriesError, SeriesSource
from app.core.vocab import Refresh
from app.features.datasets.models import Figure
from app.features.ingestion.service import (  # ingestion's public types and functions
    Benchmark,
    Source,
    figure_batches,
    last_figures,
    open_figures,
)

MAX_AGE_YEARS = 5
"""A value older than this is too stale to quote; it is skipped and reported."""
VALID_DAYS = {Refresh.WEEKLY: 14, Refresh.MONTHLY: 45, Refresh.QUARTERLY: 120,
              Refresh.YEARLY: 400}
"""How long a fetched figure stays live: one refresh cycle plus slack; then it expires (K8)."""
# How far a figure may move from its last accepted value (user, ANSWERS 129 and 130). Every change
# waits WAIT_DAYS, so the user can refuse it, and is compared with the source each night. The
# email asks for a look at the big ones. Beyond that, or outside the figure's normal range: waits
# for a person, because a mix-up of units or columns usually shows as a jump of 10 times or more.
WAIT_DAYS = 7
SMALL_POINTS, BIG_POINTS = Decimal(2), Decimal(30)  # percentages, in points
SMALL_SHARE = Decimal("0.20")  # any other figure: share of its old value
BIG_TIMES = 3  # any other figure: times higher or lower
CONCURRENT_CALLS = 4  # polite to free public APIs
FOUR_PLACES = Decimal("0.0001")  # kb_benchmarks keeps 4 decimal places


class DatasetError(ValueError):
    """The figure list or a fetch is wrong. Nothing is saved."""


@dataclass(frozen=True)
class Collected:
    benchmarks: list[Benchmark]
    skipped: list[tuple[Figure, str]]  # figure and the reason, for the reviewer
    failed: list[str]  # fetches that failed; only a preview gets here with any
    # benchmark ID -> why the source's own data makes it doubtful; it then waits for a person
    doubts: dict[str, str] = field(default_factory=dict)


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

    benchmarks, skipped, doubts = [], [], {}
    for figure, observation in pairs:
        if isinstance(observation, SeriesError):
            continue  # listed in failed
        if observation is None:
            skipped.append((figure, "the source has no value"))
        elif observation.year < today.year - MAX_AGE_YEARS or observation.year > today.year:
            skipped.append((figure, f"value is from {observation.year}"))
        else:
            new = _benchmark(figure, observation, register[figure.source], today)
            benchmarks.append(new)
            if observation.doubt:
                doubts[new.benchmark_id] = observation.doubt
    return Collected(benchmarks, skipped, failed, doubts)


@dataclass(frozen=True)
class RefreshPlan:
    due: list[str]  # sources whose figures need fetching now
    open: list[str]  # other sources with waiting or refused figures, compared every night


async def plan_refresh(
    reader: ReadDatabase, figures: Sequence[Figure], register: Mapping[str, Source],
    today: dt.date,
) -> RefreshPlan:
    """A source is due once its newest figures enter the last quarter of their life, so new ones
    can be approved before the old ones expire (quarterly figures: 30 days before). A batch that
    is pending or was refused (held) counts as fetched, so it does not make the source due."""
    newest: dict[str, dt.date] = {}
    still_open: set[str] = set()
    for row in await figure_batches(reader, today):
        source, until = row["source_id"], _day(row["valid_until"])
        newest[source] = max(newest.get(source, until), until)
        if row["status"] in ("pending", "held"):
            still_open.add(source)
    due = []
    for source in sorted({figure.source for figure in figures}):
        days = VALID_DAYS.get(register[source].refresh)
        if days is None:
            continue  # refreshed by hand only
        if source not in newest or newest[source] < today + dt.timedelta(days=days // 4):
            due.append(source)
    wanted = {figure.source for figure in figures}
    return RefreshPlan(due, sorted((still_open & wanted) - set(due)))


Key = tuple[str, str, str]  # industry, metric, geography


@dataclass(frozen=True)
class Check:
    """What one night's download means for one source."""

    fresh: Collected  # figures to review: new ones, and ones the source has changed
    replaced: list[Row]  # waiting or refused figures whose value the source has changed
    ready: dict[str, list[Benchmark]]  # batch ID -> figures that waited WAIT_DAYS: go live
    waiting: dict[str, list[str]]  # batch ID -> what it waits for, then a line per figure
    missing: list[str]  # waited WAIT_DAYS, but the source no longer gives them


async def check(
    reader: ReadDatabase, source: Source, figures: Sequence[Figure],
    sources: Mapping[str, SeriesSource], register: Mapping[str, Source], today: dt.date, due: bool,
) -> Check:
    """Downloads one source's figures and compares them with the ones still waiting or refused.
    due: a full refresh, every figure is new. Otherwise only the open figures are downloaded."""
    rows = await open_figures(reader, source.id, today)
    open_keys = {_row_key(row) for row in rows}
    mine = [f for f in figures if f.source == source.id
            and (due or (f.industry, f.metric, f.geography) in open_keys)]
    collected = await collect(mine, sources, register, today)
    now = {_key(b): b for b in collected.benchmarks}
    if due:
        return Check(collected, [r for r in rows if _row_key(r) in now], {}, {}, [])

    unchanged = [r for r in rows if _row_key(r) in now and _same(r, now[_row_key(r)])]
    replaced = [r for r in rows if _row_key(r) in now and not _same(r, now[_row_key(r)])]
    known = {_row_key(r) for r in unchanged}
    fresh = [b for key, b in now.items() if key not in known]

    last = await _last(reader, source.id)
    ranges = {(f.industry, f.metric, f.geography): f for f in mine}
    result = Check(Collected(fresh, [], [], collected.doubts), replaced, {}, {}, [])
    batches: dict[str, list[Row]] = {}
    for row in rows:
        if row["status"] == "pending" and row not in replaced:
            batches.setdefault(row["batch_id"], []).append(row)
    for batch_id, batch in batches.items():
        gone = [r for r in batch if _row_key(r) not in now]
        live_on = _live_on(batch, source)
        over = live_on is not None and today >= live_on
        if gone and over:
            result.missing.extend(f"{r['benchmark_id']} (batch {batch_id})" for r in gone)
        sizes = [compare(last.get(_row_key(r)), now[_row_key(r)], ranges[_row_key(r)],
                         collected.doubts.get(r["benchmark_id"]))[0]
                 for r in batch if r not in gone]
        person = bool(gone) or live_on is None or "person" in sizes
        if over and not person:
            result.ready[batch_id] = [now[_row_key(r)] for r in batch]
            continue
        state = "waiting for approval" if person else f"live on {live_on:%d %B %Y} unless refused"
        result.waiting[batch_id] = [f"{len(batch)} figures {state}", *(
            f"{r['metric']}, {r['industry']}, {r['geography']}: {plain(r['value'])} {r['unit']} "
            f"({r['year']})  [{r['benchmark_id']}]" for r in batch)]
    return result


def _live_on(batch: Sequence[Row], source: Source) -> dt.date | None:
    """The day a waiting batch may go live by itself; None for sources refreshed by hand."""
    days = VALID_DAYS.get(source.refresh)
    if days is None:
        return None
    until = max(_day(row["valid_until"]) for row in batch)
    loaded = until - dt.timedelta(days=days)  # valid_until counts from the day of the download
    return loaded + dt.timedelta(days=WAIT_DAYS)


@dataclass(frozen=True)
class Review:
    """One source's new figures by how far each moved, with one email line per change."""

    same: list[Benchmark]  # not a change: live at once, only its expiry date moves
    week: list[Benchmark]  # small and big changes: live after WAIT_DAYS unless refused
    waiting: list[Benchmark]  # a person must decide
    small_lines: list[str]
    big_lines: list[str]
    waiting_lines: list[str]
    lost: list[str]  # live now, but the source no longer has a usable value


async def review(
    reader: ReadDatabase, source: str, figures: Sequence[Figure], collected: Collected,
    today: dt.date,
) -> Review:
    """Sorts one source's new figures by how far each moved from the last accepted figure of
    the same metric, industry and place."""
    last = await _last(reader, source)
    ranges = {(f.industry, f.metric, f.geography): f for f in figures if f.source == source}
    result = Review([], [], [], [], [], [], [])
    for b in collected.benchmarks:
        size, change = compare(last.get(_key(b)), b, ranges[_key(b)],
                               collected.doubts.get(b.benchmark_id))
        line = f"{b.metric}, {b.industry}, {b.geography}: {change}  [{b.benchmark_id}]"
        if size == "same":
            result.same.append(b)
        elif size == "person":
            result.waiting.append(b)
            result.waiting_lines.append(line)
        else:
            result.week.append(b)
            (result.big_lines if size == "big" else result.small_lines).append(line)
    for figure, reason in collected.skipped:
        old = last.get((figure.industry, figure.metric, figure.geography))
        if old is not None and old["status"] == "approved":
            result.lost.append(f"{figure.metric}, {figure.industry}, {figure.geography}: {reason}")
    return result


def compare(
    old: Row | None, new: Benchmark, figure: Figure, doubt: str | None = None,
) -> tuple[str, str]:
    """("same", "small", "big" or "person", the change in words). "person": it never goes live
    by itself."""
    change = f"{plain(new.value)} {new.unit} ({new.year})"
    if old is not None:
        if _same(old, new):
            return "same", change
        change = f"{plain(old['value'])} {old['unit']} ({old['year']}) -> {change}"
    outside = not figure.low <= new.value <= figure.high
    if outside:
        change += f", outside its normal range {figure.low} to {figure.high}"
    if doubt:
        change += f", {doubt}"
    if old is None:
        return "person", f"{change}, no earlier value to compare with"
    size = change_size(old["unit"], Decimal(old["value"]), new.unit, new.value)
    if outside or doubt or size == "extreme" or new.year < int(old["year"]):
        return "person", change
    return size, change


def plain(value: Decimal | str) -> str:
    """6.0000 -> 6, for emails."""
    text = f"{Decimal(value):f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


async def _last(reader: ReadDatabase, source: str) -> dict[Key, Row]:
    """The last accepted figure per metric, industry and place: live, or else expired."""
    last: dict[Key, Row] = {}
    for row in await last_figures(reader, source):
        last.setdefault(_row_key(row), row)
    return last


def _row_key(row: Row) -> Key:
    return row["industry"], row["metric"], row["geography"]


def _key(b: Benchmark) -> Key:
    return b.industry, b.metric, b.geography


def _same(row: Row, b: Benchmark) -> bool:
    return (Decimal(row["value"]), row["unit"], int(row["year"])) == (b.value, b.unit, b.year)


def _day(value: dt.date) -> dt.date:
    return value.date() if isinstance(value, dt.datetime) else value  # Oracle DATE


def change_size(old_unit: str, old: Decimal, unit: str, new: Decimal) -> str:
    """"small", "big" or "extreme" (see the limits above)."""
    if old_unit != unit:
        return "extreme"
    move = abs(new - old)
    if unit == "percent":
        return "small" if move <= SMALL_POINTS else "big" if move <= BIG_POINTS else "extreme"
    if move <= abs(old) * SMALL_SHARE:
        return "small"
    if old <= 0 or new <= 0:  # "times higher" has no meaning
        return "extreme"
    return "big" if max(old, new) <= min(old, new) * BIG_TIMES else "extreme"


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
