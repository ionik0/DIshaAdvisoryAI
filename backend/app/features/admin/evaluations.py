"""Read only the explicitly configured summary. Never serve report files or answer text."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError

from app.core.config import Settings
from app.core.ports import Counters
from app.features.monitoring.service import Day, history

Count = Annotated[int, Field(ge=0, le=1000000, strict=True)]


class CaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,79}$")
    status: Literal["pass", "fail", "review", "untested"]
    source: Literal["missing", "saved", "Groq record"]


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    generated: AwareDatetime
    revision: str = Field(pattern=r"^[a-f0-9]{7,40}$|^local$")
    passed: Count
    failed: Count
    skipped: Count
    incomplete: bool
    cases: list[CaseResult] = Field(min_length=1, max_length=1000)


class Dashboard(BaseModel):
    checked: AwareDatetime
    snapshot: Snapshot | None
    report_state: Literal["available", "missing", "invalid"]
    monitoring: Literal["available", "unconfigured", "unavailable"]
    days: list[Day]


def read_snapshot(path: str) -> Snapshot:
    with Path(path).open("rb") as stream:
        data = stream.read(256001)
    if len(data) > 256000:
        raise ValueError("Oversized report")
    snapshot = Snapshot.model_validate_json(data)
    if len({case.id for case in snapshot.cases}) != len(snapshot.cases):
        raise ValueError("Duplicate case")
    return snapshot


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
    if settings.redis_url.get_secret_value():
        days = await history(counters)
        result.monitoring = "available" if days is not None else "unavailable"
        result.days = days or []
    return result
