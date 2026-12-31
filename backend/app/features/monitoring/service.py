"""No identifiers or text. One Redis pipeline per stream and one read per dashboard."""

import logging
from datetime import UTC, date, datetime, timedelta

from pydantic import BaseModel

from app.core.dates import india_today
from app.core.ports import Counters, CountersUnavailableError

log = logging.getLogger(__name__)
DAYS = 7


class Day(BaseModel):
    day: date
    answered: int
    clarified: int
    failed: int
    interrupted: int
    busy: int
    calls: int
    tokens: int
    elapsed_ms: int
    helpful: int
    wrong: int


FIELDS = tuple(key for key in Day.model_fields if key != "day")


def _key(day: date, name: str) -> str:
    return f"eval:v1:{day.isoformat()}:{name}"


async def record(
    counters: Counters, end: str, busy: bool, ms: int, calls: int, tokens: int,
) -> None:
    outcome = end if end in {"answered", "clarified", "failed"} else "interrupted"
    values = {outcome: 1, "calls": calls, "tokens": tokens, "elapsed_ms": ms}
    if busy:
        values["busy"] = 1  # subset, never count this as another session
    await _write(counters, values)


async def feedback(counters: Counters, choice: str) -> None:
    """Count accepted actions only, including changes to an earlier choice."""
    if choice in {"helpful", "wrong"}:
        await _write(counters, {choice: 1})


async def _write(counters: Counters, values: dict[str, int]) -> None:
    day = india_today(datetime.now(UTC))
    try:
        await counters.increment_metrics(
            {_key(day, name): value for name, value in values.items()}, DAYS * 86400
        )
    except Exception:  # noqa: BLE001 - telemetry must not break session settlement
        log.warning("boardroom monitoring unavailable")


async def history(counters: Counters) -> list[Day] | None:
    today = india_today(datetime.now(UTC))
    days = [today - timedelta(days=i) for i in range(DAYS)]
    try:
        values = await counters.read_metrics([_key(day, field) for day in days for field in FIELDS])
    except CountersUnavailableError:
        return None
    width = len(FIELDS)
    return [
        Day(day=day, **dict(zip(FIELDS, values[i*width:(i+1)*width], strict=True)))
        for i, day in enumerate(days)
    ]
