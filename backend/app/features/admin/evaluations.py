"""Read only the explicitly configured summary. Never serve report files or answer text."""

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.core.ports import Counters
from app.features.admin.evaluation_runs import store
from app.features.monitoring.service import Day, history

Count = Annotated[int, Field(ge=0, le=1000000, strict=True)]


class CaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,79}$")
    status: Literal["pass", "fail", "review", "untested"]
    source: Literal["missing", "saved", "Groq record"]


class ComponentChecks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    passed: Count
    failed: Count
    skipped: Count
    failed_checks: list[Annotated[str, Field(max_length=180)]] = Field(max_length=12)


class OfflineRun(BaseModel):
    generated: AwareDatetime
    components: dict[Literal["specialists", "answers", "retrieval", "app"], ComponentChecks]


class LiveRun(BaseModel):
    generated: AwareDatetime
    passed: Count
    failed: Count
    review: Count
    total: Count
    status: Literal["completed", "failed", "stopped", "interrupted"]


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    generated: AwareDatetime
    revision: str = Field(pattern=r"^[a-f0-9]{7,40}$|^local$")
    passed: Count
    failed: Count
    skipped: Count
    incomplete: bool
    cases: list[CaseResult] = Field(min_length=1, max_length=1000)
    components: dict[Literal["specialists", "answers", "retrieval", "app"], ComponentChecks] = Field(
        default_factory=dict
    )


class Dashboard(BaseModel):
    checked: AwareDatetime
    snapshot: Snapshot | None
    report_state: Literal["available", "missing", "invalid"]
    monitoring: Literal["available", "unconfigured", "unavailable"]
    days: list[Day]
    offline_run: OfflineRun | None = None
    live_run: LiveRun | None = None


def read_snapshot(path: str) -> Snapshot:
    with Path(path).open("rb") as stream:
        data = stream.read(256001)
    if len(data) > 256000:
        raise ValueError("Oversized report")
    snapshot = Snapshot.model_validate_json(data)
    if len({case.id for case in snapshot.cases}) != len(snapshot.cases):
        raise ValueError("Duplicate case")
    return snapshot


def latest_runs(path: str) -> tuple[OfflineRun | None, LiveRun | None]:
    with store(Path(path).resolve()) as db:
        row = db.execute("""
            SELECT created, summary FROM runs
            WHERE mode='offline' AND status IN ('completed','failed')
            AND json_type(summary,'$.components')='object'
            ORDER BY rowid DESC LIMIT 1
        """).fetchone()
        live = db.execute("""
            SELECT id, created, total, status FROM runs
            WHERE mode IN ('all','review') AND status IN ('completed','failed','stopped','interrupted')
            AND complete > 0 ORDER BY rowid DESC LIMIT 1
        """).fetchone()
        scores = dict(db.execute(
            "SELECT status, count(*) FROM results WHERE run=? GROUP BY status", (live["id"],)
        ).fetchall()) if live is not None else {}
    offline_report = OfflineRun(generated=datetime.fromtimestamp(row["created"], UTC),
                               components=json.loads(row["summary"])["components"]) if row else None
    live_report = LiveRun(generated=datetime.fromtimestamp(live["created"], UTC),
                          passed=scores.get("pass", 0), failed=scores.get("fail", 0),
                          review=scores.get("review", 0), total=live["total"],
                          status=live["status"]) if live else None
    return offline_report, live_report


async def dashboard(settings: Settings, counters: Counters) -> Dashboard:
    result = Dashboard(checked=datetime.now(UTC), snapshot=None, report_state="missing",
                       monitoring="unconfigured", days=[])
    if settings.evaluation_snapshot:
        try:
            result.snapshot = await asyncio.to_thread(read_snapshot, settings.evaluation_snapshot)
            result.report_state = "available"
        except FileNotFoundError:
            pass
        except (OSError, ValueError, ValidationError):
            result.report_state = "invalid"
    if settings.evaluation_database:
        try:
            result.offline_run, result.live_run = await asyncio.to_thread(
                latest_runs, settings.evaluation_database
            )
        except (sqlite3.Error, ValueError):
            pass  # The published report and activity can still be displayed.
    if settings.redis_url.get_secret_value():
        days = await history(counters)
        result.monitoring = "available" if days is not None else "unavailable"
        result.days = days or []
    return result
