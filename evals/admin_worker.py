"""Runs on the admin host in a separate process with a restricted environment."""

import asyncio
import hashlib
import json
import os
import sys
import tempfile
import time
from dataclasses import asdict
from pathlib import Path

import collect
from component_checks import offline_components
from app.features.admin import evaluation_runs as runs
from quality import CATALOG, OUTPUTS, assess
from run import execute


class BudgetStop(Exception):
    pass


class GuardedGroq(collect.GroqLLM):
    def __init__(self, path, run, key):
        super().__init__(key, "https://api.groq.com/openai/v1", timeout_s=45, max_retries=0)
        self.path, self.run = path, run
        self.lock = asyncio.Lock()
        self.last = 0.0
        self.halted = False
        self._client.event_hooks["response"].append(self.check_response)

    async def check_response(self, response):
        remaining = response.headers.get("x-ratelimit-remaining-requests")
        if response.status_code in (401, 403, 429) or response.status_code >= 500:
            self.halted = True
        if remaining and remaining.isdecimal() and int(remaining) <= 10:
            self.halted = True

    async def complete(self, model, *args, **kwargs):
        async with self.lock:
            await asyncio.sleep(max(0, self.last + 7 - time.monotonic()))
            if self.halted:
                raise BudgetStop()
            now = int(time.time())
            with runs.store(self.path) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("DELETE FROM requests WHERE sent <= ?", (now - 86400,))
                if db.execute("SELECT count(*) FROM requests").fetchone()[0] >= runs.LIVE_CAP:
                    self.halted = True
                    raise BudgetStop()
                db.execute("INSERT INTO requests VALUES(?)", (now,))
                db.commit()
            self.last = time.monotonic()
            return await super().complete(model, *args, **kwargs)


def read_run(path, run):
    with runs.store(path) as db:
        return db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone()


def stopping(path, run):
    row = read_run(path, run)
    return row["stop"] or row["status"] != "running" or time.time() >= row["created"] + 1200


def save(path, run, case, directory, record=None, error=None):
    score = assess(case, directory)
    if error:
        score.update(status="fail", notes=[error])
    record = record or {}
    signature = hashlib.sha256(json.dumps(asdict(case), sort_keys=True).encode()).hexdigest()
    detail = dict(question=case.question, rubric=case.rubric, notes=score["notes"],
                  answer=record.get("output"), usage=record.get("usage", []),
                  source=score["source"], time=record.get("time"), error=error, case_signature=signature)
    with runs.store(path) as db:
        encoded = json.dumps(detail)
        # A repeated import of the same saved answer keeps the team's review.
        prior = None
        if detail["time"] and detail["answer"] is not None:
            prior = db.execute("""
                SELECT decision,note,reviewer FROM results
                WHERE case_id=? AND decision IS NOT NULL
                AND json_extract(detail,'$.time')=json_extract(?,'$.time')
                AND json_extract(detail,'$.answer')=json_extract(?,'$.answer')
                AND json_extract(detail,'$.question')=? AND json_extract(detail,'$.rubric')=?
                ORDER BY rowid DESC LIMIT 1
            """, (case.id, encoded, encoded, case.question, case.rubric)).fetchone()
        db.execute("""
            INSERT INTO results(run,case_id,status,detail,decision,note,reviewer)
            VALUES(?,?,?,?,?,?,?)
        """, (run, case.id, score["status"], encoded, *(tuple(prior) if prior else (None, None, None))))
        db.execute("UPDATE runs SET complete=complete+1 WHERE id=?", (run,))
        db.commit()


def set_plan(path, run, ids, parent=None):
    with runs.store(path) as db:
        if parent:
            db.execute("""
                INSERT INTO results SELECT ?,case_id,status,detail,decision,note,reviewer
                FROM results WHERE run=? AND json_extract(detail,'$.error') IS NULL
            """, (run, parent))
        db.execute("""
            UPDATE runs SET total=?,summary=?,complete=(SELECT count(*) FROM results WHERE run=?)
            WHERE id=?
        """, (len(ids), json.dumps({"cases": ids}), run, run))
        db.commit()


def offline(path, run, directory, saved_only):
    set_plan(path, run, list(CATALOG))
    checks = []
    if not saved_only:
        for suite in ("backend", "kb"):
            if stopping(path, run):
                return "stopped", None
            checks.extend(execute(suite, directory, ci=True))
    for case in CATALOG.values():
        if stopping(path, run):
            return "stopped", None
        source = OUTPUTS / (case.id + ".json")
        record = None
        if source.is_file() and source.stat().st_size <= 128000:
            try:
                record = json.loads(source.read_text(encoding="utf-8"))
            except ValueError:
                pass
        save(path, run, case, OUTPUTS, record)
    counts = {status: sum(c["status"] == status for c in checks)
              for status in ("pass", "fail", "untested")}
    return ("failed" if counts["fail"] else "completed"), (
        {"checks": counts, "components": offline_components(checks)}
        if not saved_only else {"message": "Saved answers imported."}
    )


def live_plan(path, row):
    if row["parent"]:
        parent = read_run(path, row["parent"])
        summary = json.loads(parent["summary"]) if parent["summary"] else None
        if summary and "cases" in summary:
            return summary["cases"]
        # A worker that failed before recording a plan has no completed cases to copy.
    if row["mode"] == "all":
        return list(CATALOG)
    flagged = {result["case_id"] for result in runs.attention(path)}
    return [case_id for case_id in CATALOG if case_id in flagged]


async def live(path, run, row, directory):
    ids = live_plan(path, row)
    set_plan(path, run, ids, row["parent"])
    plan = {"cases": ids}
    done = {result["case_id"] for result in runs.results(path, run)}
    client = GuardedGroq(path, run, os.environ["DISHA_EVAL_GROQ_KEY"])
    try:
        for case_id in ids:
            if case_id in done:
                continue
            if stopping(path, run) or client.halted:
                return "stopped", plan | {"message": "Run stopped. Completed answers were saved."}
            case = CATALOG[case_id]
            limited = collect.Limited(client, 7 if case.role == "board" else 1)
            try:
                output = await collect.sample(case, limited)
                if limited.stopped:
                    raise ValueError("Incomplete answer")
            except Exception:
                if client.halted:
                    return "stopped", plan | {"message": "Stopped to protect free quota or because Groq was unavailable."}
                save(path, run, case, directory, {"usage": limited.usage},
                     "The model did not return a usable answer.")
                continue
            record = {"case": asdict(case), "output": output, "source": "groq",
                      "usage": limited.usage, "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
            (directory / f"{case_id}.json").write_text(json.dumps(record), encoding="utf-8")
            save(path, run, case, directory, record)
    finally:
        await client.close()
    return "completed", plan


def test_version():
    # A content identifier distinguishes local edits and installations without Git.
    fingerprint = hashlib.sha256()
    for folder in ("backend/app", "kb/app", "evals"):
        base = runs.ROOT / folder
        files = base.glob("*") if folder == "evals" else base.rglob("*")
        for file in sorted(files):
            if file.is_file() and file.suffix in (".py", ".md", ".toml"):
                fingerprint.update(str(file.relative_to(runs.ROOT).as_posix()).encode())
                fingerprint.update(b"\0" + file.read_bytes() + b"\0")
    return fingerprint.hexdigest()[:12]


def main():
    path, run = Path(sys.argv[1]), sys.argv[2]
    row = read_run(path, run)
    version = None
    try:
        if row["mode"] != "saved":
            version = test_version()
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            if row["mode"] in ("offline", "saved"):
                status, summary = offline(path, run, directory, row["mode"] == "saved")
            else:
                status, summary = asyncio.run(live(path, run, row, directory))
    except Exception:
        latest = read_run(path, run)
        summary = json.loads(latest["summary"]) if latest["summary"] else {}
        status, summary = "failed", summary | {"message": "The worker could not complete this run."}
    if version:
        summary = (summary or {}) | {"version": version}
    runs.finish(path, run, status, summary)


if __name__ == "__main__":
    main()
