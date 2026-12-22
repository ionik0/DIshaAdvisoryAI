"""The daily job with the fake database: every step runs on its own, removed pages are retired
only a few at a time, and a failure shows in the result (ANSWERS 116)."""

import datetime as dt
from decimal import Decimal

import pytest

from app.adapters.fake.database import FakeDatabase
from app.adapters.fake.mailer import FakeMailer
from app.adapters.fake.series import FakeSeriesSource
from app.core.db import MAX_ROWS
from app.core.ports import MailError, Observation
from app.core.vocab import Refresh, TagType
from app.features.datasets import service as datasets
from app.features.datasets.models import Figure
from app.features.ingestion import repository, service
from scripts import alerts, kb_jobs

pytestmark = pytest.mark.anyio


def keys(*names: str) -> list[dict]:
    return [{"content_key": name} for name in names]


async def run(db: FakeDatabase, file_keys: set[str]) -> bool:
    return await kb_jobs.daily(db, db, file_keys)


async def test_a_good_day_changes_nothing_and_passes(capsys) -> None:
    db = FakeDatabase()
    db.answers.extend([{"ok": 1}, None, keys("faq/a", "faq/b")])
    assert await run(db, {"faq/a", "faq/b"})
    out = capsys.readouterr().out
    assert "keep-alive: ok" in out and "expire: ok" in out and "removed files: none" in out
    assert not any(c.sql == repository.RETIRE_ITEM for c in db.calls)


async def test_a_page_whose_file_is_gone_is_retired_not_deleted(capsys) -> None:
    db = FakeDatabase()
    db.answers.extend([{"ok": 1}, None, keys("faq/a", "faq/old"), [2, 1]])
    assert await run(db, {"faq/a"})
    retire = next(c for c in db.calls if c.sql == repository.RETIRE_ITEM)
    assert retire.params == [{"content_key": "faq/old"}]
    assert db.saved["kb_ingest_log"][0]["actor"] == "daily job"
    assert "retired faq/old" in capsys.readouterr().out


async def test_many_missing_files_change_nothing_and_fail(capsys) -> None:
    db = FakeDatabase()
    gone = [f"faq/x{i}" for i in range(service.MAX_AUTO_RETIRE + 1)]
    db.answers.extend([{"ok": 1}, None, keys("faq/a", *gone)])
    assert not await run(db, {"faq/a"})
    assert not any(c.sql == repository.RETIRE_ITEM for c in db.calls)
    assert "nothing was retired" in capsys.readouterr().out


async def test_no_content_files_never_retire_anything() -> None:
    db = FakeDatabase()
    db.answers.extend([{"ok": 1}, None, keys("faq/a")])
    assert not await run(db, set())  # e.g. content/ missing from the deploy
    assert not any(c.sql == repository.RETIRE_ITEM for c in db.calls)


async def test_a_failed_step_does_not_stop_the_next_one(capsys) -> None:
    db = FakeDatabase()
    db.answers.extend([None, RuntimeError("down"), keys("faq/a")])  # no ping answer, expire fails
    assert not await run(db, {"faq/a"})
    out = capsys.readouterr().out
    assert "keep-alive: FAILED" in out and "expire: FAILED" in out
    assert "removed files: none" in out  # the third step still ran


async def test_too_many_pages_for_one_check_is_reported() -> None:
    db = FakeDatabase()
    db.answers.append(keys(*[f"faq/p{i}" for i in range(MAX_ROWS)]))
    with pytest.raises(service.IngestError, match="paging"):
        await service.retire_removed(db, {"faq/p0"}, "daily job")


async def test_the_check_reads_only_shared_pages_still_in_the_kb() -> None:
    sql = repository.CONTENT_KEYS
    assert "business_id IS NULL" in sql and "'retired'" not in sql


# --- step 4: official figures -------------------------------------------------------------------

TODAY = dt.date(2026, 12, 22)
SERIES = {"world-bank": "A.B.C", "sec-form-d": "D.E.F"}


def figures() -> list[Figure]:
    return [Figure(source=source, series=series, metric="inflation", unit="percent",
                   industry="all", geography="IN", low=0, high=60)
            for source, series in SERIES.items()]


REGISTER = {source: service.Source(
    id=source, name=source, url="https://example.org", licence="open", terms_checked_on=TODAY,
    reviewer="r", tag_type=TagType.MARKET_DATA, refresh=Refresh.QUARTERLY) for source in SERIES}


def loader(source: str, failing: bool = False, empty: bool = False) -> FakeSeriesSource:
    seen = Observation(year=2025, value=Decimal("2.4"), published_on=TODAY)
    series = SERIES[source]
    return FakeSeriesSource({(series, "IN"): None if empty else seen},
                            failing=frozenset({series} if failing else ()))


def batch(source: str, days_left: int, status: str = "approved") -> dict:
    until = dt.datetime.combine(TODAY + dt.timedelta(days=days_left), dt.time())  # Oracle DATE
    return {"source_id": source, "batch_id": f"b-{source}", "status": status,
            "valid_until": until}


async def refresh(db: FakeDatabase, mailer: FakeMailer | None = None,
                  **loaders: FakeSeriesSource) -> bool:
    sources = {source: loader(source) for source in SERIES} | {
        name.replace("_", "-"): value for name, value in loaders.items()}
    return await kb_jobs.refresh_figures(db, db, figures(), REGISTER, sources, TODAY,
                                         mailer)


def loaded(db: FakeDatabase) -> list[str]:
    return [row["source_id"] for row in db.saved.get("kb_benchmarks", []) if "source_id" in row]


async def test_figures_are_fetched_only_in_the_last_quarter_of_their_life(capsys) -> None:
    db = FakeDatabase()
    db.answers.append([batch("sec-form-d", 29), batch("world-bank", 30)])  # 120-day figures
    assert await refresh(db)
    assert loaded(db) == ["sec-form-d"]
    assert "waiting for approval" in capsys.readouterr().out
    assert not any("'approved' WHERE" in c.sql for c in db.calls)  # never live by itself (K2)


async def test_fresh_figures_mean_no_fetch_and_no_write(capsys) -> None:
    db = FakeDatabase()
    db.answers.append([batch(source, 100) for source in SERIES])
    assert await refresh(db)
    assert db.saved == {} and "nothing due" in capsys.readouterr().out


async def test_one_failing_source_does_not_stop_the_other(capsys) -> None:
    db = FakeDatabase()  # no figures yet: both are due
    assert not await refresh(db, sec_form_d=loader("sec-form-d", failing=True))
    assert loaded(db) == ["world-bank"]
    assert "sec-form-d FAILED" in capsys.readouterr().out


async def test_a_source_with_nothing_recent_saves_no_empty_batch(capsys) -> None:
    db = FakeDatabase()
    assert not await refresh(db, sec_form_d=loader("sec-form-d", empty=True))
    assert loaded(db) == ["world-bank"]
    assert "no recent values" in capsys.readouterr().out


async def test_a_database_error_fails_the_step_without_its_text(capsys) -> None:
    db = FakeDatabase()
    db.answers.append(RuntimeError("secret detail"))
    assert not await refresh(db)
    out = capsys.readouterr().out
    assert "figures: FAILED (RuntimeError)" in out and "secret" not in out


# --- approval and emails, day by day (ANSWERS 130) ----------------------------------------------

INFLATION = "bm_world-bank_2025_in_all_inflation"


class FiguresDb(FakeDatabase):
    """Remembers kb_benchmarks between days and does what each figure statement does."""

    def __init__(self, *rows: dict) -> None:
        super().__init__()
        self.rows = list(rows)

    async def fetch_all(self, sql, params, limit, business_id=None) -> list[dict]:
        await super().fetch_all(sql, params, limit, business_id)  # its checks and call list
        if sql == repository.LAST_FIGURES:
            rows = [r for r in self.rows if r["source_id"] == params["source_id"]
                    and r["status"] in ("approved", "expired")]
            return sorted(rows, key=lambda r: (r["status"], -r["year"]))
        rows = [r for r in self.rows if r["valid_until"] >= params["today"]]
        if sql == repository.FIGURE_BATCHES:
            return [r for r in rows if r["status"] in ("approved", "pending", "held")]
        rows = [r for r in rows if r["source_id"] == params["source_id"]]
        assert sql == repository.OPEN_FIGURES
        return [r for r in rows if r["status"] in ("pending", "held")]

    async def execute_batch(self, steps, business_id=None) -> list[int]:
        counts = await super().execute_batch(steps, business_id)
        for sql, params in steps:
            for p in params:
                self._apply(sql, p)
        return counts

    def _apply(self, sql: str, p: dict) -> None:
        def move(old: tuple[str, ...], new: str, **where: str) -> None:
            for r in self.rows:
                if r["status"] in old and all(r[k] == v for k, v in where.items()):
                    r["status"] = new

        if sql == repository.INSERT_BENCHMARK:
            self.rows.append({**p, "status": "pending"})
        elif sql == repository.RETIRE_OLD_BENCHMARKS:
            for r in [r for r in self.rows
                      if r["batch_id"] == p["batch_id"] and r["status"] == "pending"]:
                move(("approved",), "retired", **{k: r[k] for k in (
                    "source_id", "industry", "metric", "geography")})
        elif sql == repository.APPROVE_BENCHMARKS:
            move(("pending",), "approved", batch_id=p["batch_id"])
        elif sql == repository.HOLD_BENCHMARKS:
            move(("pending",), "held", batch_id=p["batch_id"])
        elif sql == repository.HOLD_FIGURE:
            move(("pending",), "held", **p)
        elif sql == repository.REPLACE_FIGURE:
            move(("pending", "held"), "retired", **p)

    def seen_by_founders(self) -> str | None:
        """The newest live inflation figure."""
        live = sorted((r["year"], str(r["value"])) for r in self.rows
                      if r["status"] == "approved" and r["metric"] == "inflation")
        return datasets.plain(live[-1][1]) if live else None

    def waiting_batch(self) -> str:
        [batch_id] = {r["batch_id"] for r in self.rows if r["status"] == "pending"}
        return batch_id


def live(value: str, year: int = 2024, days_left: int = 5, **changes: object) -> dict:
    return {"benchmark_id": f"bm_world-bank_{year}_in_all_inflation", "batch_id": "old",
            "source_id": "world-bank", "industry": "all", "metric": "inflation",
            "geography": "IN", "value": value, "unit": "percent", "year": year,
            "valid_until": TODAY + dt.timedelta(days=days_left), "status": "approved", **changes}


async def night(db: FiguresDb, day: int, value: str | None, year: int = 2025,
                failing: bool = False, doubt: str | None = None,
                ) -> tuple[bool, list[tuple[str, str]]]:
    """Runs step 4 on that day (1 = TODAY) with the source giving `value`."""
    today, mailer = TODAY + dt.timedelta(days=day - 1), FakeMailer()
    seen = value and Observation(year=year, value=Decimal(value), published_on=TODAY,
                                 doubt=doubt)
    source = FakeSeriesSource({("A.B.C", "IN"): seen or None},
                              failing=frozenset({"A.B.C"} if failing else ()))
    for r in db.rows:  # what the job's expire step does before this one
        if r["status"] == "approved" and r["valid_until"] < today:
            r["status"] = "expired"
    ok = await kb_jobs.refresh_figures(db, db, figures()[:1], REGISTER, {"world-bank": source},
                                       today, mailer)
    return ok, mailer.sent


@pytest.mark.parametrize("approve_early", [True, False])
async def test_the_agreed_example(approve_early: bool) -> None:
    """Day 1 the source says 50 by mistake, day 2 it corrects it to 6 (ANSWERS 130)."""
    db = FiguresDb(live("5", days_left=29))
    ok, [(subject, text)] = await night(db, 1, "50")
    assert ok and "need you" in subject and "5 percent (2024) -> 50" in text
    assert db.seen_by_founders() == "5"

    ok, [(subject, text)] = await night(db, 2, "6")
    assert ok and "go live on 30 December 2026" in subject  # day 9
    assert "The source changed these" in text and "50" in text and "-> 6" in text
    assert db.seen_by_founders() == "5"
    if approve_early:
        batch_id = db.waiting_batch()
        assert f"approve {batch_id}" in text
        await service.approve_batch(db, batch_id, "me", TODAY)
        assert db.seen_by_founders() == "6"

    for day in range(3, 9):
        assert await night(db, day, "6") == (True, [])  # nothing new: no email
        assert db.seen_by_founders() == ("6" if approve_early else "5")
    ok, sent = await night(db, 9, "6")
    assert ok and db.seen_by_founders() == "6"
    assert len(sent) == (0 if approve_early else 1)
    [current] = [r for r in db.rows if r["status"] == "approved"]
    assert current["year"] == 2025  # the old year's figure is switched off, not left beside it
    if sent:
        assert "now live" in sent[0][0] and "retire-figure" in sent[0][1]
        assert db.saved["kb_ingest_log"][-1]["actor"] == kb_jobs.AUTO_ACTOR


@pytest.mark.parametrize("old, big", [("2.5", False), ("4.4", False), ("4.5", True),
                                      ("32.4", True)])
async def test_every_change_waits_a_week_and_big_ones_are_pointed_out(old: str, big: bool) -> None:
    db = FiguresDb(live(old, days_left=29))
    ok, [(subject, text)] = await night(db, 1, "2.4")
    assert ok and db.seen_by_founders() == old
    assert ("please look" in subject) == big and f"{old} percent (2024) -> 2.4" in text
    await night(db, 7, "2.4")
    assert db.seen_by_founders() == old
    await night(db, 8, "2.4")
    assert db.seen_by_founders() == "2.4"


async def test_an_unchanged_figure_is_renewed_at_once_without_an_email() -> None:
    db = FiguresDb(live("2.4", year=2025))
    assert await night(db, 1, "2.4") == (True, [])
    [current] = [r for r in db.rows if r["status"] == "approved"]
    assert current["valid_until"] == TODAY + dt.timedelta(days=120)


@pytest.mark.parametrize("rows", [
    [live("32.5", days_left=29)],  # more than 30 points
    [],  # nothing live to compare with
    [live("2.4", days_left=29, unit="USD")],  # another unit
    [live("2.4", days_left=29, year=2026)],  # older than the live figure
    [live("50", days_left=29), live("2.4", days_left=29, year=2023)],  # the newest year counts
])
async def test_anything_else_waits_for_a_person_however_long(rows: list[dict]) -> None:
    db = FiguresDb(*rows)
    before = db.seen_by_founders()
    ok, [(subject, text)] = await night(db, 1, "2.4")
    batch_id = db.waiting_batch()
    assert ok and "world-bank figures need you" in subject
    assert f"approve {batch_id}" in text and f"hold {batch_id}" in text
    for day in (8, 25):
        assert await night(db, day, "2.4") == (True, [])
        assert db.waiting_batch() == batch_id and db.seen_by_founders() == before


async def test_a_value_outside_its_range_waits_for_a_person() -> None:
    db = FiguresDb(live("50", days_left=29))
    _, [(subject, text)] = await night(db, 1, "61")  # 11 points, but the range ends at 60
    assert "need you" in subject and "outside its normal range 0 to 60" in text
    await night(db, 9, "61")
    assert db.seen_by_founders() == "50"


async def test_a_figure_from_a_table_that_does_not_add_up_waits_for_a_person() -> None:
    db = FiguresDb(live("5", days_left=29))
    _, [(subject, text)] = await night(db, 1, "6", doubt="the table does not add up")
    assert "need you" in subject and "the table does not add up" in text
    await night(db, 9, "6", doubt="the table does not add up")
    assert db.seen_by_founders() == "5"


async def test_waiting_figures_and_their_day_are_in_the_nightly_lines(capsys) -> None:
    db = FiguresDb(live("5", days_left=29))
    await night(db, 1, "6")
    capsys.readouterr()
    await night(db, 3, "6")
    line = capsys.readouterr().out
    assert "live on 29 December 2026 unless refused" in line
    assert f"6 percent (2025)  [{INFLATION}]" in line
    subject, text = kb_jobs.weekly_text([line])
    assert "1 batches of figures go live soon" in subject and "approve BATCH" in text


async def test_a_change_goes_live_even_if_the_old_figure_expires_meanwhile() -> None:
    db = FiguresDb(live("5", days_left=29))
    await night(db, 1, "9")
    await night(db, 26, "6")  # a late correction gets its own 7 days: day 33
    await night(db, 32, "6")
    assert db.seen_by_founders() is None  # expired after day 30; an old figure is not kept longer
    _, [(subject, _)] = await night(db, 33, "6")
    assert "now live" in subject and db.seen_by_founders() == "6"


async def test_after_a_wrong_figure_is_taken_offline_the_next_one_needs_a_person() -> None:
    db = FiguresDb(live("9", year=2025, status="retired"))
    _, [(subject, text)] = await night(db, 1, "6")
    assert "need you" in subject and "no earlier value" in text


async def test_a_refused_figure_stays_out_until_the_source_changes_it() -> None:
    db = FiguresDb(live("5", days_left=29))
    await night(db, 1, "9")
    await service.hold_batch(db, db.waiting_batch(), "me")
    assert await night(db, 9, "9") == (True, []) and db.seen_by_founders() == "5"
    _, [(subject, _)] = await night(db, 10, "6")  # the source corrected it
    assert "go live on 07 January 2027" in subject
    await night(db, 17, "6")
    assert db.seen_by_founders() == "6"


async def test_a_mistake_taken_back_to_the_live_value_drops_the_waiting_one() -> None:
    db = FiguresDb(live("5", days_left=29))
    await night(db, 1, "9")
    ok, [(subject, text)] = await night(db, 2, "5", year=2024)
    assert ok and "nothing to do" in subject and "9" in text
    await night(db, 20, "5", year=2024)
    assert db.seen_by_founders() == "5"


async def test_a_figure_that_cannot_be_checked_does_not_go_live() -> None:
    db = FiguresDb(live("5", days_left=29))
    await night(db, 1, "6")
    assert (await night(db, 8, "6", failing=True))[0] is False  # the source is down
    assert (await night(db, 8, None))[0] is False  # the source no longer gives it
    assert db.seen_by_founders() == "5"
    assert (await night(db, 9, "6"))[0] and db.seen_by_founders() == "6"  # tried again


async def test_one_wrong_figure_can_be_refused_without_the_others() -> None:
    db = FiguresDb(
        live("5", batch_id="new", benchmark_id="bm_a_2025_in_all_xx", metric="xx",
             status="pending"),
        live("9", batch_id="new", benchmark_id=INFLATION, status="pending"),
        live("4", batch_id="old", benchmark_id=INFLATION, metric="inflation"))
    assert await service.hold_figure(db, "new", INFLATION, "me") == 1
    await service.approve_batch(db, "new", "me", TODAY)
    # the refused figure is not live and did not retire the live version of itself
    assert [r["status"] for r in db.rows] == ["approved", "held", "approved"]
    assert "status = 'pending'" in repository.RETIRE_OLD_BENCHMARKS
    with pytest.raises(service.IngestError):
        await service.hold_figure(db, "new", "x' OR '1'='1", "me")


async def test_one_extreme_figure_does_not_hold_back_the_others() -> None:
    db = FiguresDb(live("2.5", days_left=29), live("50", days_left=29, metric="growth"))
    both = [Figure(source="world-bank", series="A.B.C", metric=metric, unit="percent",
                   industry="all", geography="IN", low=0, high=60)
            for metric in ("inflation", "growth")]
    mailer = FakeMailer()
    for days in (0, 7):
        await kb_jobs.refresh_figures(db, db, both, REGISTER, {"world-bank": loader("world-bank")},
                                      TODAY + dt.timedelta(days=days), mailer)
    new = {r["metric"]: r["status"] for r in db.rows if r["batch_id"] != "old"}
    assert new == {"inflation": "approved", "growth": "pending"}
    text = mailer.sent[0][1]
    assert text.index("WAITING FOR YOU") < text.index("Small changes")


async def test_a_wrong_figure_can_be_taken_offline() -> None:
    db = FakeDatabase()
    await service.retire_figure(db, "bm_world-bank_2025_in_all_inflation", "r")
    assert any(c.sql == repository.RETIRE_FIGURE for c in db.calls)
    assert "DELETE" not in repository.RETIRE_FIGURE
    for bad in ("inflation", "bm_x' OR '1'='1", "bm_" + "a" * 200):
        with pytest.raises(service.IngestError):
            await service.retire_figure(db, bad, "r")


async def test_a_figure_that_was_not_emailed_fails_the_run() -> None:
    assert not await refresh(FakeDatabase(), FakeMailer(fail=MailError("status 401")))


async def test_a_failed_job_emails_what_it_said_but_no_unknown_error_text(capsys) -> None:
    async def work(say) -> bool:
        say("keep-alive: ok")
        raise RuntimeError("row text of a founder")

    mailer = FakeMailer()
    assert not await alerts.run_job("daily job", mailer, work)
    [(subject, text)] = mailer.sent
    assert "FAILED" in subject and "keep-alive: ok" in text and "RuntimeError" in text
    assert "founder" not in text + capsys.readouterr().out


async def test_a_good_job_sends_no_failure_email() -> None:
    async def work(say) -> bool:
        return True

    mailer = FakeMailer()
    assert await alerts.run_job("backup", mailer, work) and mailer.sent == []


def test_the_monday_email_says_fine_only_when_nothing_waits() -> None:
    assert kb_jobs.weekly_text(["expire: ok"])[0] == "all fine"
    subject, text = kb_jobs.weekly_text(["figures: x batch b1 is waiting for approval"])
    assert "1 batches of figures wait for you" in subject and "b1" in text


async def test_stopped_backups_fail_the_daily_job(tmp_path, capsys) -> None:
    now = dt.datetime(2026, 12, 22, 20, 30)
    assert not await kb_jobs.check_backup(None, now)
    assert not await kb_jobs.check_backup(tmp_path, now)  # none yet
    (tmp_path / "kb-20261221-210000.dkb").touch()  # made but never uploaded
    assert not await kb_jobs.check_backup(tmp_path, now)
    (tmp_path / "kb-20261221-210000.dkb.uploaded").touch()
    assert await kb_jobs.check_backup(tmp_path, now)
    assert not await kb_jobs.check_backup(tmp_path, now + dt.timedelta(days=3))
