"""Private evaluation history on the admin host. Only the admin router uses this store."""

import json
import sqlite3
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[4]
LEASE = 1800
LIVE_CAP = 70


@contextmanager
def store(path):
    db = sqlite3.connect(path, timeout=5)
    try:
        db.row_factory = sqlite3.Row
        db.executescript("""
          CREATE TABLE IF NOT EXISTS runs (
            id TEXT PRIMARY KEY, mode TEXT NOT NULL, status TEXT NOT NULL,
            created INTEGER NOT NULL, stop INTEGER NOT NULL DEFAULT 0,
            total INTEGER NOT NULL DEFAULT 0, complete INTEGER NOT NULL DEFAULT 0,
            summary TEXT, parent TEXT, actor TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS results (
            run TEXT NOT NULL, case_id TEXT NOT NULL, status TEXT NOT NULL,
            detail TEXT NOT NULL, decision TEXT, note TEXT, reviewer TEXT,
            PRIMARY KEY(run, case_id)
          );
          CREATE TABLE IF NOT EXISTS requests (sent INTEGER NOT NULL);
        """)
        yield db
    finally:
        db.close()


def expire(db):
    db.execute("UPDATE runs SET status='interrupted' WHERE status='running' AND created < ?",
               (int(time.time()) - LEASE,))


def start(path, mode, actor, resume, key):
    run = uuid4().hex
    with store(path) as db:
        db.execute("BEGIN IMMEDIATE")
        expire(db)
        if db.execute("SELECT 1 FROM runs WHERE status='running'").fetchone():
            raise ValueError("An evaluation run is already active.")
        if resume:
            prior = db.execute("SELECT mode, status FROM runs WHERE id=?", (resume,)).fetchone()
            if not prior or prior["mode"] not in ("all", "review") or prior["status"] not in (
                "stopped", "interrupted", "failed"
            ):
                raise ValueError("Choose an incomplete live run to resume.")
            mode = prior["mode"]
        if mode in ("all", "review") and not key:
            raise ValueError("A free-only evaluation key must be configured.")
        db.execute("INSERT INTO runs(id,mode,status,created,actor,parent) VALUES(?,?,'running',?,?,?)",
                   (run, mode, int(time.time()), actor, resume))
        db.commit()
    try:
        import os
        env = {name: value for name, value in os.environ.items() if name.upper() in {
            "PATH", "SYSTEMROOT", "USERPROFILE", "TEMP", "TMP", "LOCALAPPDATA",
            "APPDATA", "HOME", "WINDIR", "COMSPEC",
        }}
        if mode in ("all", "review"):
            env["DISHA_EVAL_GROQ_KEY"] = key
        subprocess.Popen(
            [sys.executable, "-B", str(ROOT / "evals/admin_worker.py"), str(path), run],
            cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=sys.platform != "win32",
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except OSError:
        finish(path, run, "failed", {"message": "Evaluation worker could not start."})
    return run


def finish(path, run, status, summary=None):
    with store(path) as db:
        db.execute("UPDATE runs SET status=?,summary=? WHERE id=? AND status='running'",
                   (status, json.dumps(summary), run))
        db.commit()


def history(path):
    with store(path) as db:
        expire(db)
        rows = db.execute("SELECT * FROM runs ORDER BY created DESC, rowid DESC LIMIT 30").fetchall()
        db.commit()
    return [dict(row) | {"summary": json.loads(row["summary"]) if row["summary"] else None}
            for row in rows]


def attention(path):
    """Use the newest available result per case and respect the team's review decision."""
    with store(path) as db:
        pending = db.execute("""
            WITH latest AS (
                SELECT r.run, r.case_id, r.status, r.decision,
                       row_number() OVER (
                           PARTITION BY r.case_id
                           ORDER BY coalesce(
                               unixepoch(json_extract(r.detail,'$.time')),
                               CASE WHEN v.mode IN ('all','review') THEN v.created ELSE 0 END
                           ) DESC, v.rowid DESC
                       ) AS rank
                FROM results r JOIN runs v ON v.id = r.run
                WHERE r.status != 'untested' AND v.status != 'running'
                AND v.rowid IN (SELECT rowid FROM runs ORDER BY rowid DESC LIMIT 30)
            )
            SELECT run, case_id, status, decision FROM latest
            WHERE rank = 1 AND (
                decision = 'needs_fix' OR (decision IS NULL AND status IN ('fail','review'))
            )
            ORDER BY status = 'fail' DESC, decision = 'needs_fix' DESC, case_id
        """).fetchall()
    return [dict(row) for row in pending]


def results(path, run):
    with store(path) as db:
        rows = db.execute("""
            SELECT case_id, status, decision,
                   json_extract(detail, '$.question') AS question,
                   json_extract(detail, '$.rubric') AS rubric,
                   json_extract(detail, '$.case_signature') AS case_signature
            FROM results WHERE run=? ORDER BY rowid
        """, (run,)).fetchall()
    return [dict(row) for row in rows]


def detail(path, run, case_id):
    with store(path) as db:
        row = db.execute("SELECT * FROM results WHERE run=? AND case_id=?", (run, case_id)).fetchone()
        if not row:
            return None
        previous = db.execute("""
            SELECT r.run,r.status,r.detail FROM results r JOIN runs v ON v.id=r.run
            WHERE r.case_id=? AND v.rowid < (SELECT rowid FROM runs WHERE id=?)
            ORDER BY v.rowid DESC LIMIT 1
        """, (case_id, run)).fetchone()
    return dict(row) | {
        "detail": json.loads(row["detail"]),
        "previous": dict(previous) | {"detail": json.loads(previous["detail"])} if previous else None,
    }


def review(path, run, case_id, decision, note, actor):
    with store(path) as db:
        updated = db.execute("""
            UPDATE results SET decision=?,note=?,reviewer=? WHERE run=? AND case_id=?
        """, (decision, note, actor, run, case_id))
        db.commit()
        return bool(updated.rowcount)


def stop(path, run):
    with store(path) as db:
        updated = db.execute("UPDATE runs SET stop=1 WHERE id=? AND status='running'", (run,))
        db.commit()
        return bool(updated.rowcount)
