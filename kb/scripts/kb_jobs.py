"""Scheduled KB jobs (run from kb/; the server's timer runs `daily` once a day, ANSWERS 116):

    uv run python scripts/kb_jobs.py daily

daily, in order, each step on its own (one failing does not stop the next):
1. keep-alive: one tiny query, because an Always Free Autonomous Database stops after 7 idle
   days.
2. expire: Disha pages and figures past their valid_until leave the live KB (K8).
3. removed files: pages whose file is gone from content/ are retired (marked, never deleted),
   up to 3 a day; more than that changes nothing and is reported, because it means a deploy
   went wrong.
4. figures: a source whose official figures are in the last quarter of their life is fetched
   again (ANSWERS 130). A change waits 7 days while the old figure stays live, so the user can
   approve or refuse it sooner, then goes live. Every night the waiting and refused figures are
   compared with the source; one the source has changed is replaced and starts its own 7 days.
   Extreme changes (over 30 points for percentages, over 3 times for the rest), values outside
   the figure's normal range (content/datasets.toml), numbers from a table that does not add up
   and first-time figures wait for approval.
   Every change is emailed. One failing source does not stop the others.
5. backup check: the newest confirmed upload is at most 2 days old.
Emails (Brevo, when set up): every update of the figures, a failed run, and "all fine" every
Monday, so a missing Monday email means the job has stopped.
Exit code 0 when every step worked, 1 otherwise, so the timer shows a failed run. Needs
DB_KB_DSN and the read and write users in kb/.env, plus the data.gov.in key and SEC contact
email for step 4; no models.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

KB = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(KB))

from app.adapters.brevo.client import open_mailer  # noqa: E402
from app.adapters.oracle.database import open_databases  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.core.db import ping  # noqa: E402
from app.core.models import india_today  # noqa: E402
from app.core.ports import (  # noqa: E402
    Mailer,
    MailError,
    ReadDatabase,
    SeriesSource,
    WriteDatabase,
)
from app.features.backup import service as backup  # noqa: E402
from app.features.datasets import service as datasets  # noqa: E402
from app.features.datasets.models import Figure  # noqa: E402
from app.features.ingestion import service  # noqa: E402
from app.features.ingestion.files import read_items, read_register  # noqa: E402
from scripts import alerts  # noqa: E402
from scripts.alerts import Say  # noqa: E402
from scripts.kb_datasets import open_sources  # noqa: E402

CONTENT = KB / "content"
ACTOR = "daily job"
AUTO_ACTOR = "daily job (auto)"  # approver in the log (ANSWERS 130)
MAX_BACKUP_AGE = dt.timedelta(days=2)
MONDAY = 0
RUN = "docker compose -f deploy/compose.kb.yml run --rm daily python scripts/kb_content.py"


async def daily(reader: ReadDatabase, writer: WriteDatabase, file_keys: set[str],
                say: Say = print) -> bool:
    """Runs steps 1 to 3; True when all of them worked."""
    ok = True
    try:
        if not await ping(reader):
            raise RuntimeError("the database did not answer")
        say("keep-alive: ok")
    except Exception as exc:  # noqa: BLE001 (report and go on to the next step)
        say(f"keep-alive: FAILED ({type(exc).__name__})")
        ok = False
    try:
        await service.expire_due(writer, india_today())
        say("expire: ok")
    except Exception as exc:  # noqa: BLE001
        say(f"expire: FAILED ({type(exc).__name__})")
        ok = False
    try:
        removed, retired = await service.retire_removed(writer, file_keys, ACTOR)
        if not removed:
            say("removed files: none")
        elif retired:
            say(f"removed files: retired {', '.join(removed)}")
        else:
            say(f"removed files: {len(removed)} pages have no file; more than "
                  f"{service.MAX_AUTO_RETIRE}, so nothing was retired. Check the deploy, then "
                  f"run kb_content.py retire for each page that should go: {', '.join(removed)}")
            ok = False
    except service.IngestError as exc:  # our own message, no data in it
        say(f"removed files: FAILED ({exc})")
        ok = False
    except Exception as exc:  # noqa: BLE001 (the error type only; its text may hold data)
        say(f"removed files: FAILED ({type(exc).__name__})")
        ok = False
    return ok


async def refresh_figures(
    reader: ReadDatabase, writer: WriteDatabase, figures: Sequence[Figure],
    register: Mapping[str, service.Source], sources: Mapping[str, SeriesSource], today: dt.date,
    mailer: Mailer | None = None, say: Say = print,
) -> bool:
    """Step 4; True when every source that was looked at worked."""
    try:
        plan = await datasets.plan_refresh(reader, figures, register, today)
    except Exception as exc:  # noqa: BLE001 (the error type only; its text may hold data)
        say(f"figures: FAILED ({type(exc).__name__})")
        return False
    if not plan.due:
        say("figures: nothing due")
    ok = True
    for source in [*plan.open, *plan.due]:  # one failing does not stop the others
        try:
            ok &= await _refresh_source(reader, writer, figures, register, sources, today, mailer,
                                        say, source, source in plan.due)
        except (datasets.DatasetError, service.IngestError) as exc:  # our own messages
            say(f"figures: {source} FAILED ({exc})")
            ok = False
        except Exception as exc:  # noqa: BLE001
            say(f"figures: {source} FAILED ({type(exc).__name__})")
            ok = False
    return ok


async def _refresh_source(
    reader: ReadDatabase, writer: WriteDatabase, figures: Sequence[Figure],
    register: Mapping[str, service.Source], sources: Mapping[str, SeriesSource], today: dt.date,
    mailer: Mailer | None, say: Say, source: str, due: bool,
) -> bool:
    """One source: put figures that waited a week live, then save new and changed ones."""
    check = await datasets.check(reader, register[source], figures, sources, register, today, due)
    for figure, reason in check.fresh.skipped:
        say(f"figures: skipped {datasets.figure_name(figure)}: {reason}")
    if due and not check.fresh.benchmarks:
        raise datasets.DatasetError("no recent values; nothing saved")
    emailed = True
    for batch_id, benchmarks in check.ready.items():
        await service.approve_batch(writer, batch_id, AUTO_ACTOR, today)
        say(f"figures: {source} batch {batch_id}: {len(benchmarks)} figures went live after "
            f"{datasets.WAIT_DAYS} days")
        emailed &= await alerts.send(mailer, *live_email(source, benchmarks))
    for batch_id, (state, *lines) in check.waiting.items():
        say("\n  - ".join([f"figures: {source} batch {batch_id}: {state}", *lines]))
    if check.fresh.benchmarks or check.replaced:
        review = await datasets.review(reader, source, figures, check.fresh, today)
        _, week_id, waiting_id = await service.load_figures(
            writer, dict(register), review.same, [review.week, review.waiting], ACTOR,
            AUTO_ACTOR, today, check.replaced)
        say(f"figures: {source}: {len(review.same)} unchanged, {len(check.replaced)} replaced")
        if week_id:
            say(f"figures: {source} batch {week_id}: {len(review.week)} figures go live in "
                f"{datasets.WAIT_DAYS} days unless refused")
        if waiting_id:
            say(f"figures: {source} batch {waiting_id}: {len(review.waiting)} figures "
                "waiting for approval")
        dropped = [] if due else [
            f"{datasets.plain(row['value'])} {row['unit']} ({row['year']})  "
            f"[{row['benchmark_id']}]"
            for row in check.replaced]
        if week_id or waiting_id or review.lost or dropped:
            emailed &= await alerts.send(mailer, *figures_email(
                source, review, week_id, waiting_id, dropped, today))
    if check.missing:
        raise datasets.DatasetError("the source no longer gives these waiting figures, approve "
                                    f"or refuse them: {', '.join(check.missing)}")
    return emailed


def live_email(source: str, benchmarks: Sequence[service.Benchmark]) -> tuple[str, str]:
    """(subject, text) when figures went live after their week."""
    return f"{source}: {len(benchmarks)} new figures are now live", "\n".join([
        "Nobody refused them, and the source still says the same.",
        *(f"- {b.metric}, {b.industry}, {b.geography}: "
          f"{datasets.plain(b.value)} {b.unit} ({b.year})  [{b.benchmark_id}]"
          for b in benchmarks), "",
        "If one is wrong, take it offline, on the server, in kb/, with the ID in [ ]:",
        f"  {RUN} retire-figure ID --reviewer YOUR_NAME"])


def figures_email(
    source: str, review: datasets.Review, week_id: str | None, waiting_id: str | None,
    dropped: Sequence[str], today: dt.date,
) -> tuple[str, str]:
    """(subject, text): every change of one update, what needs a person first (ANSWERS 130)."""
    parts: list[str] = []
    live_on = f"{today + dt.timedelta(days=datasets.WAIT_DAYS):%d %B %Y}"

    def part(title: str, lines: Sequence[str]) -> None:
        if lines:
            parts.extend([f"{title} ({len(lines)})", *(f"- {line}" for line in lines), ""])

    def commands(batch_id: str, right: str) -> None:
        parts.extend([
            "On the server, in kb/:",
            f"  {right}: {RUN} approve {batch_id} --reviewer YOUR_NAME",
            f"  one is wrong: {RUN} hold {batch_id} --figure ID_IN_BRACKETS --reviewer YOUR_NAME",
            f"  all are wrong: {RUN} hold {batch_id} --reviewer YOUR_NAME", ""])

    part("The source changed these, so the values you were told before will not go live", dropped)
    if waiting_id:
        part("WAITING FOR YOU: these never go live by themselves", review.waiting_lines)
        parts.append("Check them on the source's website. Refuse wrong ones before you approve.")
        commands(waiting_id, "right")
    if week_id:
        part("BIG JUMPS: please look", review.big_lines)
        part("Small changes", review.small_lines)
        parts.append(f"These changes go live by themselves on {live_on}. The source is checked "
                     "every night until then; if it changes a value, you get a new email.")
        commands(week_id, "right, put them live now")
    part("No longer given by the source; the old figure stays until it expires", review.lost)
    if waiting_id or week_id:
        parts.append("Until a new figure is live, founders see the old one, up to its expiry date.")
    if waiting_id:
        subject = f"{source} figures need you"
    elif week_id:
        subject = f"{source}: {len(review.week)} figures go live on {live_on}"
        if review.big_lines:
            subject += f", please look at {len(review.big_lines)}"
    else:
        subject = f"{source} figures checked, nothing to do"
    return subject, "\n".join(parts)


async def check_backup(folder: Path | None, now: dt.datetime, say: Say = print) -> bool:
    """Step 5: the newest confirmed upload is recent. `now` is UTC."""
    if folder is None:
        say("backup check: FAILED (KB_BACKUP_DIR is not set, so there are no backups)")
        return False
    made = await asyncio.to_thread(backup.last_upload, folder)
    if made is None or now - made > MAX_BACKUP_AGE:
        say(f"backup check: FAILED (last uploaded backup: {made or 'none yet'})")
        return False
    say(f"backup check: ok (last uploaded {made} UTC)")
    return True


def weekly_text(lines: Sequence[str]) -> tuple[str, str]:
    """(subject, text) of the Monday email. Figures wait 7 days, so every waiting one is in at
    least one Monday email before it goes live."""
    approval = sum("waiting for approval" in line for line in lines)
    soon = sum("unless refused" in line for line in lines)
    notes = []
    if approval:
        notes.append(f"{approval} batches of figures wait for you")
    if soon:
        notes.append(f"{soon} batches of figures go live soon")
    commands = ["", "To decide about waiting figures, on the server, in kb/:",
                f"  right: {RUN} approve BATCH --reviewer YOUR_NAME",
                f"  one is wrong: {RUN} hold BATCH --figure ID_IN_BRACKETS --reviewer YOUR_NAME",
                f"  all are wrong: {RUN} hold BATCH --reviewer YOUR_NAME"] if notes else []
    return "; ".join(["running", *notes]) if notes else "all fine", "\n".join([
        "The daily job and the backups are working. Last night:", "", *lines, *commands, "",
        "This email comes every Monday. If it does not arrive, the server or the job has stopped: "
        "tell the developer."])


async def main() -> int:
    settings = Settings()
    mailer = open_mailer(settings)
    today = india_today()

    async def work(say: Say) -> bool:
        lines: list[str] = []

        def note(line: str) -> None:
            say(line)
            lines.append(line)

        reader, writer = open_databases(settings)
        if reader is None or writer is None:
            note("daily needs DB_KB_DSN and the read and write users in kb/.env")
            return False
        sources = open_sources(settings)
        try:
            keys = {item.key for item in read_items(CONTENT) if item.key}
            results = [
                await daily(reader, writer, keys, note),
                await refresh_figures(
                    reader, writer, datasets.read_figures(CONTENT / "datasets.toml"),
                    read_register(CONTENT / "sources.toml"), sources, today, mailer, note),
                await check_backup(settings.kb_backup_dir,
                                   dt.datetime.now(dt.UTC).replace(tzinfo=None), note),
            ]
        finally:
            for source in sources.values():
                await source.close()
            await reader.close()
            await writer.close()
        if all(results) and today.weekday() == MONDAY:
            return await alerts.send(mailer, *weekly_text(lines))
        return all(results)

    return 0 if await alerts.run_job("daily job", mailer, work) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("job", choices=["daily"])
    parser.parse_args()
    try:
        sys.exit(asyncio.run(main()))
    except MailError as exc:  # alerts half set up
        print(f"FAILED: {exc}")
        sys.exit(1)
